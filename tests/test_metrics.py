import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from conftest import text_only_output

from rosetta.contracts import bind_inputs
from rosetta.metrics import evaluate_metrics, scalar
from rosetta.query import QueryError
from rosetta.sources import load_inputs
from rosetta.spec import Formula, Metric, TransformationSpec


def test_metrics_are_computed_on_bound_tables(
    spec_payload: dict[str, Any], monthly_workbook: Path, memo_docx: Path, chart_png: Path
) -> None:
    spec = TransformationSpec.model_validate(spec_payload)
    bound = bind_inputs(spec.inputs, load_inputs([monthly_workbook, memo_docx, chart_png]))

    results = evaluate_metrics(spec.metrics, bound.tables)

    assert list(results) == ["revenue_by_region", "latest_month"]
    assert results["revenue_by_region"].to_dict(orient="records") == [
        {"region": "North", "total": 255_500},
        {"region": "South", "total": 98_250},
    ]
    assert results["latest_month"].loc[0, "month_max"] == pd.Timestamp("2026-11-01")


def test_failing_metric_is_named(spec_payload: dict[str, Any], sales_csv: Path) -> None:
    spec_payload["inputs"] = [{"role": "revenue", "kind": "table", "file_pattern": "*.csv"}]
    spec_payload["output"] = text_only_output()
    spec = TransformationSpec.model_validate(spec_payload)
    bound = bind_inputs(spec.inputs, load_inputs([sales_csv]))

    with pytest.raises(QueryError, match=r"Metric 'latest_month': Unknown column\(s\) \['month'\]"):
        evaluate_metrics(spec.metrics, bound.tables)


@pytest.fixture
def revenue_tables(spec_payload: dict[str, Any], monthly_workbook: Path) -> Any:
    spec = TransformationSpec.model_validate(spec_payload)
    return bind_inputs(spec.inputs[:1], load_inputs([monthly_workbook])).tables


def _sum_of_revenue(name: str, selector: str) -> Metric:
    return Metric.model_validate(
        {
            "name": name,
            "query": {
                "table": "revenue",
                "filters": [{"column": "month", "op": "eq", "value": selector}],
                "aggregations": [{"column": "revenue", "function": "sum"}],
            },
        }
    )


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("(latest - previous) / previous", (98_250 - 135_500) / 135_500),
        ("latest - previous", -37_250),
        ("latest / previous", 98_250 / 135_500),
        ("1 - previous / latest", 1 - 135_500 / 98_250),
    ],
)
def test_formula_compares_latest_and_previous_periods(
    revenue_tables: Any, expression: str, expected: float
) -> None:
    metrics = [
        Metric(
            name="change",
            formula=Formula(expression=expression),
        ),
        _sum_of_revenue("latest", "@latest"),
        _sum_of_revenue("previous", "@previous"),
    ]

    results = evaluate_metrics(metrics, revenue_tables)

    assert list(results) == ["change", "latest", "previous"]
    assert scalar(results["change"]) == pytest.approx(expected)


def test_division_by_zero_gives_nan(revenue_tables: Any) -> None:
    zero = Metric.model_validate(
        {
            "name": "zero",
            "query": {
                "table": "revenue",
                "filters": [{"column": "region", "op": "eq", "value": "West"}],
                "aggregations": [{"column": "revenue", "function": "sum"}],
            },
        }
    )
    metrics = [
        _sum_of_revenue("latest", "@latest"),
        zero,
        Metric(name="change", formula=Formula(expression="(latest - zero) / zero")),
    ]

    assert math.isnan(scalar(evaluate_metrics(metrics, revenue_tables)["change"]))


def test_formula_on_a_date_is_reported(revenue_tables: Any) -> None:
    metrics = [
        Metric.model_validate(
            {
                "name": "last",
                "query": {
                    "table": "revenue",
                    "aggregations": [{"column": "month", "function": "max"}],
                },
            }
        ),
        Metric(name="change", formula=Formula(expression="last - last")),
    ]

    with pytest.raises(QueryError, match=r"Metric 'change': 'last' is not a number"):
        evaluate_metrics(metrics, revenue_tables)
