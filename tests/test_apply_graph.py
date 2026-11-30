from pathlib import Path
from typing import Any

import pptx
import pytest
from fakes import ScriptedChatModel, replies
from langchain_core.messages import BaseMessage

from rosetta.contracts import BoundInputs, bind_inputs
from rosetta.graphs.apply import apply_spec
from rosetta.sources import load_inputs
from rosetta.spec import TransformationSpec


@pytest.fixture
def paths(monthly_workbook: Path, memo_docx: Path, chart_png: Path) -> list[Path]:
    return [monthly_workbook, memo_docx, chart_png]


def prepare(payload: dict[str, Any], paths: list[Path]) -> tuple[TransformationSpec, BoundInputs]:
    spec = TransformationSpec.model_validate(payload)
    return spec, bind_inputs(spec.inputs, load_inputs(paths))


def request_text(messages: list[BaseMessage]) -> str:
    content = messages[1].content
    assert isinstance(content, list) and isinstance(content[0], dict)
    return str(content[0]["text"])


def test_text_slot_is_written_into_the_output(
    tmp_path: Path, spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    model = ScriptedChatModel(respond=replies("North leads with 255500, ahead of South."))
    spec, bound = prepare(spec_payload, paths)
    out = tmp_path / "review.md"

    result = apply_spec(model, spec, bound, out, "markdown")

    assert result.issues == []
    assert result.document.block("summary").text == "North leads with 255500, ahead of South."  # type: ignore[union-attr]
    assert out.read_text(encoding="utf-8").endswith("North leads with 255500, ahead of South.\n")
    assert len(model.calls) == 1


def test_each_text_slot_gets_its_own_request(
    tmp_path: Path, spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    spec_payload["output"]["pages"][0]["slots"].append(
        {"id": "outlook", "kind": "text", "instructions": "Write the outlook.", "inputs": ["memo"]}
    )

    def respond(messages: list[BaseMessage]) -> str:
        request = request_text(messages)
        return "Outlook is stable." if "Write the outlook." in request else "North leads."

    model = ScriptedChatModel(respond=respond)
    spec, bound = prepare(spec_payload, paths)

    result = apply_spec(model, spec, bound, tmp_path / "review.md", "markdown")

    assert result.document.block("summary").text == "North leads."  # type: ignore[union-attr]
    assert result.document.block("outlook").text == "Outlook is stable."  # type: ignore[union-attr]
    assert len(model.calls) == 2
    outlook_request = next(
        request_text(call) for call in model.calls if "outlook" in request_text(call)
    )
    assert "Figures:" not in outlook_request


def test_unresolved_problems_are_reported_and_the_file_written(
    tmp_path: Path, spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    model = ScriptedChatModel(respond=replies("Revenue jumped by 42.5%."))
    spec, bound = prepare(spec_payload, paths)
    out = tmp_path / "review.md"

    result = apply_spec(model, spec, bound, out, "markdown")

    assert result.issues == [
        "Slot 'summary': These numbers are not in the provided figures: 42.5. "
        "Use only the figures you were given, written exactly as provided."
    ]
    assert "Revenue jumped by 42.5%." in out.read_text(encoding="utf-8")
    assert len(model.calls) == 2


def test_spec_without_text_slots_never_calls_the_model(
    tmp_path: Path, spec_payload: dict[str, Any], paths: list[Path]
) -> None:
    spec_payload["output"]["pages"][0]["slots"].pop()
    model = ScriptedChatModel(respond=replies("unused"))
    spec, bound = prepare(spec_payload, paths)

    result = apply_spec(model, spec, bound, tmp_path / "review.md", "markdown")

    assert result.issues == []
    assert model.calls == []


def test_written_text_fills_a_presentation_template(
    tmp_path: Path, spec_payload: dict[str, Any], paths: list[Path], review_template: Path
) -> None:
    spec_payload["output"].update({"format": "pptx", "template": review_template.name})
    targets = ["KPI 1", "Regions", "Trend", "Visual", "Comment"]
    for slot, target in zip(spec_payload["output"]["pages"][0]["slots"], targets, strict=True):
        slot["target"] = f"shape:{target}"
    model = ScriptedChatModel(respond=replies("North leads.\nSouth follows."))
    spec, bound = prepare(spec_payload, paths)
    out = tmp_path / "review.pptx"

    apply_spec(model, spec, bound, out, "pptx", review_template)

    shapes = {shape.name: shape for shape in pptx.Presentation(str(out)).slides[0].shapes}
    assert shapes["Comment"].text_frame.text == "North leads.\nSouth follows."
