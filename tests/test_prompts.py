import base64
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from rosetta.contracts import BoundInputs, bind_inputs
from rosetta.metrics import evaluate_metrics
from rosetta.numbers import check_text
from rosetta.prompts import DOCUMENT_CHARS, context_texts, writing_messages
from rosetta.sources import load_inputs
from rosetta.spec import TextSlot, TransformationSpec


def prepare(
    payload: dict[str, Any], paths: list[Path]
) -> tuple[TransformationSpec, TextSlot, dict[str, Any], BoundInputs]:
    spec = TransformationSpec.model_validate(payload)
    bound = bind_inputs(spec.inputs, load_inputs(paths))
    results = evaluate_metrics(spec.metrics, bound.tables)
    [slot] = [slot for slot in spec.output.slots if isinstance(slot, TextSlot)]
    return spec, slot, results, bound


@pytest.fixture
def paths(monthly_workbook: Path, memo_docx: Path, chart_png: Path) -> list[Path]:
    return [monthly_workbook, memo_docx, chart_png]


def test_system_message_sets_language_tone_and_rules(
    spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    spec_payload["output"].update({"language": "fr", "tone": "factual"})
    spec_payload["output"]["pages"][0]["slots"][4]["max_chars"] = 300

    system, _ = writing_messages(*_args(spec_payload, paths))

    assert isinstance(system, SystemMessage)
    assert system.content == (
        "You write one passage of a document, in French. The tone is factual.\n"
        "Rules:\n"
        "- Use only the figures listed in the request. "
        "Never compute, estimate or invent a number.\n"
        "- Copy every figure exactly as it is written, including its unit.\n"
        "- The names before the figures are identifiers: never write them, "
        "describe each figure in plain words.\n"
        "- Write plain text: no Markdown, no title, no bullet points.\n"
        "- Write at most 300 characters."
    )


def test_request_lists_instructions_figures_documents_and_images(
    spec_payload: dict[str, Any], paths: list[Path], chart_png: Path
) -> None:
    spec_payload["metrics"][1].update({"format": "month", "description": "latest period"})

    _, human = writing_messages(*_args(spec_payload, paths))

    assert isinstance(human, HumanMessage)
    text_block, image_block = human.content
    assert isinstance(text_block, dict) and isinstance(image_block, dict)
    assert text_block["text"] == (
        "Instructions: Summarise revenue by region for the latest month.\n"
        "\n"
        "Figures:\n"
        "- revenue_by_region:\n"
        "| region | total |\n"
        "| --- | --- |\n"
        "| North | 255500 |\n"
        "| South | 98250 |\n"
        "- latest_month: November 2026 (latest period)\n"
        "\n"
        "Documents:\n"
        "\n"
        "### memo (memo.docx)\n"
        "Board memo\n"
        "Revenue grew in every region.\n"
        "Region | Growth\n"
        "North | 12%\n"
        "Next review in January.\n"
        "\n"
        "Images attached: chart (chart.png)"
    )
    assert image_block["type"] == "image"
    assert base64.b64decode(image_block["base64"]) == chart_png.read_bytes()


def test_only_declared_inputs_are_sent(spec_payload: dict[str, Any], paths: list[Path]) -> None:
    spec_payload["output"]["pages"][0]["slots"][4].update({"metrics": [], "inputs": []})

    _, human = writing_messages(*_args(spec_payload, paths))

    assert human.content == [
        {"type": "text", "text": "Instructions: Summarise revenue by region for the latest month."}
    ]


def test_long_documents_are_truncated(
    spec_payload: dict[str, Any], paths: list[Path], tmp_path: Path
) -> None:
    long_memo = tmp_path / "memo_long.md"
    long_memo.write_text("x" * (DOCUMENT_CHARS + 50), encoding="utf-8")
    spec_payload["inputs"][1]["file_pattern"] = "memo_long.md"

    _, human = writing_messages(*_args(spec_payload, [paths[0], long_memo, paths[2]]))

    text = human.content[0]["text"]  # type: ignore[index]
    assert "x" * DOCUMENT_CHARS + " [truncated]" in text
    assert "x" * (DOCUMENT_CHARS + 1) not in text


def test_context_texts_hold_what_the_model_saw(
    spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    texts = context_texts(*_args(spec_payload, paths))

    assert texts[0] == "Summarise revenue by region for the latest month."
    assert any("| North | 255500 |" in text for text in texts)
    assert "- latest_month: 2026-11-01" in texts
    assert any("North | 12%" in text for text in texts)


def test_table_figures_use_metric_column_formats(
    spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    spec_payload["metrics"][0]["formats"] = {"total": "compact_currency"}

    texts = context_texts(*_args(spec_payload, paths))

    assert any("| North | €255.5K |" in text for text in texts)
    assert check_text("North brought in €255.5K.", texts, "en", None) == []


def _args(
    payload: dict[str, Any], paths: list[Path]
) -> tuple[TextSlot, TransformationSpec, dict[str, Any], BoundInputs]:
    spec, slot, results, bound = prepare(payload, paths)
    return slot, spec, results, bound


def test_a_figure_is_shown_with_its_decimals(
    spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    query = {"table": "revenue", "aggregations": [{"column": "revenue", "function": "mean"}]}
    spec_payload["metrics"].append({"name": "average_revenue", "query": query, "decimals": 1})
    spec_payload["output"]["pages"][0]["slots"][4]["metrics"].append("average_revenue")
    spec, slot, results, bound = prepare(spec_payload, paths)
    value = float(results["average_revenue"].iat[0, 0])

    texts = context_texts(slot, spec, results, bound)

    assert f"- average_revenue: {value:,.1f}" in texts
