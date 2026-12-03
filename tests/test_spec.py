from typing import Any

import pytest
from pydantic import ValidationError

from rosetta.profiling import logical_type
from rosetta.spec import (
    ColumnContract,
    DocumentInput,
    Formula,
    ImageInput,
    Metric,
    TableInput,
    TransformationSpec,
    empty_frame,
    ordered_metrics,
)


def test_valid_spec_parses_each_input_kind(spec_payload: dict[str, Any]) -> None:
    spec = TransformationSpec.model_validate(spec_payload)

    assert [type(contract) for contract in spec.inputs] == [TableInput, DocumentInput, ImageInput]
    assert spec.spec_version == 2
    assert [slot.kind for slot in spec.output.slots] == [
        "value",
        "table",
        "chart",
        "image",
        "text",
    ]
    assert spec.metrics[0].query.table == "revenue"


def test_kind_specific_fields_are_rejected_elsewhere(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"][1]["sheet"] = "Sheet1"

    with pytest.raises(ValidationError, match="sheet"):
        TransformationSpec.model_validate(spec_payload)


def test_roles_must_be_identifiers(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"][1]["role"] = "Board memo"

    with pytest.raises(ValidationError, match="role"):
        TransformationSpec.model_validate(spec_payload)


def test_unknown_spec_version_is_rejected(spec_payload: dict[str, Any]) -> None:
    spec_payload["spec_version"] = 3

    with pytest.raises(ValidationError, match="spec_version"):
        TransformationSpec.model_validate(spec_payload)


@pytest.mark.parametrize("change", ["version", "sections"])
def test_version_1_specs_explain_the_migration(spec_payload: dict[str, Any], change: str) -> None:
    if change == "version":
        spec_payload["spec_version"] = 1
    else:
        spec_payload["output"] = {"sections": [{"title": "Overview", "instructions": "x"}]}

    with pytest.raises(ValidationError, match=r"replace output.sections with output.pages"):
        TransformationSpec.model_validate(spec_payload)


def test_slot_kind_selects_its_fields(spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["pages"][0]["slots"][0]["instructions"] = "Not for a value"

    with pytest.raises(ValidationError, match="instructions"):
        TransformationSpec.model_validate(spec_payload)


def test_every_reference_problem_is_reported(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"].append({"role": "memo", "kind": "document", "file_pattern": "x.pdf"})
    spec_payload["metrics"].append(dict(spec_payload["metrics"][1]))
    spec_payload["metrics"].append({"name": "orders", "query": {"table": "orders"}})
    spec_payload["metrics"].append({"name": "from_memo", "query": {"table": "memo"}})

    with pytest.raises(ValidationError) as error:
        TransformationSpec.model_validate(spec_payload)

    message = str(error.value)
    assert "Duplicate input role 'memo'" in message
    assert "Duplicate metric name 'latest_month'" in message
    assert "Metric 'orders' reads unknown input 'orders'" in message
    assert "Metric 'from_memo' reads 'memo', a document; metrics can only read tables" in message


def test_output_needs_at_least_one_page(spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["pages"] = []

    with pytest.raises(ValidationError, match="pages"):
        TransformationSpec.model_validate(spec_payload)


def test_metric_columns_are_checked_against_the_contract(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"][0]["query"]["group_by"] = ["country"]
    spec_payload["metrics"][1]["query"]["aggregations"] = [{"column": "region", "function": "sum"}]

    with pytest.raises(ValidationError) as error:
        TransformationSpec.model_validate(spec_payload)

    message = str(error.value)
    assert "Metric 'revenue_by_region': Unknown column(s) ['country'] in 'revenue'" in message
    assert "Metric 'latest_month': Cannot compute sum of non-numeric column 'region'" in message


def test_date_filters_are_checked_against_the_contract(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"][1]["query"]["filters"] = [
        {"column": "month", "op": "ge", "value": "last year"}
    ]

    with pytest.raises(ValidationError, match="Column 'month' holds dates"):
        TransformationSpec.model_validate(spec_payload)


def test_table_without_declared_columns_is_not_checked(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"][0]["columns"] = []
    spec_payload["metrics"][0]["query"]["group_by"] = ["country"]

    TransformationSpec.model_validate(spec_payload)


def test_empty_frame_follows_contract_types() -> None:
    frame = empty_frame(
        [
            ColumnContract(name="month", dtype="date"),
            ColumnContract(name="units", dtype="integer"),
            ColumnContract(name="active", dtype="boolean"),
        ]
    )

    assert frame.empty
    assert [logical_type(frame[name]) for name in frame.columns] == ["date", "integer", "boolean"]


def _latest_revenue(name: str, selector: str) -> dict[str, Any]:
    return {
        "name": name,
        "query": {
            "table": "revenue",
            "filters": [{"column": "month", "op": "eq", "value": selector}],
            "aggregations": [{"column": "revenue", "function": "sum"}],
        },
    }


def test_formula_metrics_reference_scalar_metrics(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"] += [
        _latest_revenue("revenue_latest", "@latest"),
        _latest_revenue("revenue_previous", "@previous"),
        {
            "name": "revenue_change",
            "formula": {"expression": "(revenue_latest - revenue_previous) / revenue_previous"},
        },
    ]

    spec = TransformationSpec.model_validate(spec_payload)

    assert [metric.is_scalar for metric in spec.metrics] == [False, True, True, True, True]


@pytest.mark.parametrize(
    ("metric", "message"),
    [
        ({"name": "nothing"}, "needs exactly one of 'query' or 'formula'"),
        (
            {
                "name": "both",
                "query": {"table": "revenue"},
                "formula": {"expression": "a / b"},
            },
            "needs exactly one of 'query' or 'formula'",
        ),
        (
            {
                "name": "change",
                "formula": {"expression": "latest_month / margin"},
            },
            "Metric 'change' uses unknown metric 'margin'",
        ),
        (
            {
                "name": "change",
                "formula": {"expression": "revenue_by_region - latest_month"},
            },
            "Metric 'change' uses 'revenue_by_region', which is not a single value",
        ),
    ],
)
def test_invalid_metric_sources(
    spec_payload: dict[str, Any], metric: dict[str, Any], message: str
) -> None:
    spec_payload["metrics"].append(metric)

    with pytest.raises(ValidationError, match=message):
        TransformationSpec.model_validate(spec_payload)


def test_formula_cycles_are_rejected(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"] += [
        {"name": "a", "formula": {"expression": "b / latest_month"}},
        {"name": "b", "formula": {"expression": "a / latest_month"}},
    ]

    with pytest.raises(ValidationError, match="Metrics form a cycle: a -> b -> a"):
        TransformationSpec.model_validate(spec_payload)


def test_formulas_are_ordered_after_their_operands() -> None:
    metrics = [
        Metric(name="change", formula=Formula(expression="ratio_x - x")),
        Metric(name="ratio_x", formula=Formula(expression="x / y")),
        Metric.model_validate(_latest_revenue("x", "@latest")),
        Metric.model_validate(_latest_revenue("y", "@previous")),
    ]

    assert [metric.name for metric in ordered_metrics(metrics)] == ["x", "y", "ratio_x", "change"]


def test_format_on_a_table_metric_is_rejected(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"][0]["format"] = "number"

    with pytest.raises(ValidationError, match="a format only applies to a single value"):
        TransformationSpec.model_validate(spec_payload)


def test_column_formats_on_a_single_value_are_rejected(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"][1]["formats"] = {"month": "month"}

    with pytest.raises(ValidationError, match="column formats only apply to a table"):
        TransformationSpec.model_validate(spec_payload)


def test_every_slot_problem_is_reported(spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["pages"].append(
        {
            "slots": [
                {"id": "month", "kind": "static", "text": "Duplicate id"},
                {"id": "regions_value", "kind": "value", "metric": "revenue_by_region"},
                {"id": "month_chart", "kind": "chart", "metric": "latest_month"},
                {"id": "missing", "kind": "table", "metric": "margin"},
                {"id": "memo_picture", "kind": "image", "input": "memo"},
                {"id": "logo", "kind": "image", "input": "logo"},
                {
                    "id": "notes",
                    "kind": "text",
                    "instructions": "Comment.",
                    "metrics": ["margin"],
                    "inputs": ["appendix", "revenue"],
                },
            ]
        }
    )

    with pytest.raises(ValidationError) as error:
        TransformationSpec.model_validate(spec_payload)

    message = str(error.value)
    for expected in [
        "Duplicate slot id 'month'",
        "Slot 'regions_value' shows 'revenue_by_region', which is not a single value",
        "Slot 'month_chart' needs a table metric, but 'latest_month' is a single value",
        "Slot 'missing' uses unknown metric 'margin'",
        "Slot 'memo_picture' shows 'memo', a document, not an image",
        "Slot 'logo' uses unknown input 'logo'",
        "Slot 'notes' uses unknown metric 'margin'",
        "Slot 'notes' uses unknown input 'appendix'",
        "Slot 'notes' lists table 'revenue' as context",
    ]:
        assert expected in message


def test_template_needs_a_target_for_every_slot(spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["template"] = "review.pptx"
    for index, slot in enumerate(spec_payload["output"]["pages"][0]["slots"][1:]):
        slot["target"] = f"shape:Box {index}"

    with pytest.raises(
        ValidationError, match="Slot 'month' needs a target because the output uses a template"
    ):
        TransformationSpec.model_validate(spec_payload)


def test_targets_are_unique_within_a_page(spec_payload: dict[str, Any]) -> None:
    for slot in spec_payload["output"]["pages"][0]["slots"][:2]:
        slot["target"] = "shape:KPI"

    with pytest.raises(ValidationError, match="Duplicate target 'shape:KPI'"):
        TransformationSpec.model_validate(spec_payload)


def test_the_old_formula_operations_point_to_an_expression() -> None:
    with pytest.raises(
        ValidationError, match=r"use expression: '\(latest - previous\) / previous'"
    ):
        Formula.model_validate({"op": "pct_change", "value": "latest", "base": "previous"})


def test_a_formula_must_be_arithmetic() -> None:
    with pytest.raises(ValidationError, match=r"only \+ - \* /"):
        Formula(expression="latest ** 2")


REPEAT_SOURCE = {
    "table": "revenue",
    "group_by": ["region"],
    "aggregations": [
        {"column": "revenue", "function": "sum", "alias": "total"},
        {"column": "revenue", "function": "count", "alias": "orders"},
    ],
}


def test_a_query_over_a_source_is_checked_against_the_source_columns(
    spec_payload: dict[str, Any],
) -> None:
    spec_payload["metrics"].append(
        {
            "name": "busy_regions_revenue",
            "query": {
                "source": REPEAT_SOURCE,
                "filters": [{"column": "orders", "op": "ge", "value": 2}],
                "aggregations": [{"column": "total", "function": "sum"}],
            },
        }
    )

    spec = TransformationSpec.model_validate(spec_payload)

    assert spec.metrics[-1].is_scalar


def test_a_query_over_a_source_cannot_read_input_columns(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"].append(
        {
            "name": "wrong",
            "query": {
                "source": REPEAT_SOURCE,
                "aggregations": [{"column": "month", "function": "max"}],
            },
        }
    )

    with pytest.raises(
        ValidationError, match=r"Unknown column\(s\) \['month'\] in the source result"
    ):
        TransformationSpec.model_validate(spec_payload)


def test_decimals_only_apply_to_a_plain_single_value(spec_payload: dict[str, Any]) -> None:
    spec_payload["metrics"][1]["decimals"] = 1
    TransformationSpec.model_validate(spec_payload)
    spec_payload["metrics"][0]["decimals"] = 1

    with pytest.raises(ValidationError, match="decimals only apply to a single value"):
        TransformationSpec.model_validate(spec_payload)
