from pathlib import Path
from typing import Any

import pytest

from rosetta.assemble import build_document
from rosetta.contracts import bind_inputs
from rosetta.metrics import evaluate_metrics
from rosetta.output import ChartBlock, ImageBlock, OutputDocument, TableBlock, TextBlock, ValueBlock
from rosetta.sources import load_inputs
from rosetta.spec import TransformationSpec


@pytest.fixture
def inputs(monthly_workbook: Path, memo_docx: Path, chart_png: Path) -> list[Path]:
    return [monthly_workbook, memo_docx, chart_png]


def build(
    payload: dict[str, Any], inputs: list[Path], texts: dict[str, str] | None = None
) -> OutputDocument:
    spec = TransformationSpec.model_validate(payload)
    bound = bind_inputs(spec.inputs, load_inputs(inputs))
    return build_document(spec, bound, evaluate_metrics(spec.metrics, bound.tables), texts)


def test_document_follows_the_pages_and_slots(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    document = build(spec_payload, inputs)

    assert (document.title, document.language) == ("Business review", "en")
    assert [page.title for page in document.pages] == ["Overview"]
    assert [type(block) for block in document.blocks()] == [
        ValueBlock,
        TableBlock,
        ChartBlock,
        ImageBlock,
        TextBlock,
    ]


def test_value_block_is_formatted_and_labelled(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["output"]["language"] = "fr"
    spec_payload["output"]["pages"][0]["slots"][0]["format"] = "month"

    block = build(spec_payload, inputs).block("month")

    assert block == ValueBlock(slot="month", text="novembre 2026", label="Latest month")


def test_value_label_falls_back_to_description(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["metrics"][1]["description"] = "Last month in the data"
    del spec_payload["output"]["pages"][0]["slots"][0]["label"]

    block = build(spec_payload, inputs).block("month")

    assert isinstance(block, ValueBlock)
    assert (block.label, block.text) == ("Last month in the data", "2026-11-01")


def test_table_cells_use_column_formats(spec_payload: dict[str, Any], inputs: list[Path]) -> None:
    spec_payload["output"]["pages"][0]["slots"][1]["formats"] = {"total": "compact_currency"}

    block = build(spec_payload, inputs).block("regions")

    assert block == TableBlock(
        slot="regions",
        columns=["region", "total"],
        rows=[["North", "€255.5K"], ["South", "€98.2K"]],
    )


def test_table_cells_fall_back_to_metric_formats(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["metrics"][0]["formats"] = {"total": "currency"}
    plain = build(spec_payload, inputs).block("regions")
    spec_payload["output"]["pages"][0]["slots"][1]["formats"] = {"total": "compact_currency"}
    overridden = build(spec_payload, inputs).block("regions")

    assert isinstance(plain, TableBlock) and isinstance(overridden, TableBlock)
    assert plain.rows == [["North", "€255,500.00"], ["South", "€98,250.00"]]
    assert overridden.rows == [["North", "€255.5K"], ["South", "€98.2K"]]


def test_chart_block_has_categories_and_numeric_series(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    block = build(spec_payload, inputs).block("trend")

    assert block == ChartBlock(
        slot="trend", categories=["North", "South"], series={"total": [255500.0, 98250.0]}
    )


def test_chart_categories_can_be_formatted(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["metrics"].append(
        {
            "name": "by_month",
            "query": {
                "table": "revenue",
                "group_by": ["month"],
                "aggregations": [{"column": "revenue", "function": "sum"}],
            },
        }
    )
    spec_payload["output"]["pages"][0]["slots"][2].update(
        {"metric": "by_month", "chart": "line", "category_format": "month"}
    )

    block = build(spec_payload, inputs).block("trend")

    assert isinstance(block, ChartBlock)
    assert block.chart == "line"
    assert block.categories == ["September 2026", "October 2026", "November 2026"]


def test_image_block_carries_the_bound_image(
    spec_payload: dict[str, Any], inputs: list[Path], chart_png: Path
) -> None:
    block = build(spec_payload, inputs).block("visual")

    assert isinstance(block, ImageBlock)
    assert (block.name, block.mime_type) == ("chart.png", "image/png")
    assert block.data == chart_png.read_bytes()


def test_text_slots_use_written_texts_or_a_marker(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["output"]["pages"][0]["slots"].append(
        {"id": "footer", "kind": "static", "text": "Source: sales export"}
    )

    blank = build(spec_payload, inputs)
    written = build(spec_payload, inputs, {"summary": "North leads."})

    assert blank.block("summary") == TextBlock(slot="summary", text="[summary]")
    assert written.block("summary") == TextBlock(slot="summary", text="North leads.")
    assert written.block("footer") == TextBlock(slot="footer", text="Source: sales export")


def test_chart_without_numeric_series_is_reported(
    spec_payload: dict[str, Any], inputs: list[Path]
) -> None:
    spec_payload["metrics"].append(
        {
            "name": "regions_only",
            "query": {"table": "revenue", "columns": ["month", "region"]},
        }
    )
    spec_payload["output"]["pages"][0]["slots"][2]["metric"] = "regions_only"

    with pytest.raises(ValueError, match="'regions_only' needs a numeric column"):
        build(spec_payload, inputs)
