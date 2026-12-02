from pathlib import Path
from typing import Any

import pytest
from fakes import ToolCallingChatModel
from markdown_examples import make_pair, respond
from typer.testing import CliRunner

from rosetta import cli
from rosetta.cli import app
from rosetta.spec import load_spec

runner = CliRunner()


@pytest.fixture
def local_model(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    requested: list[str | None] = []

    def fake_chat_model(settings: Any, model: str | None = None) -> ToolCallingChatModel:
        requested.append(model)
        return ToolCallingChatModel(respond=respond)

    monkeypatch.setattr(cli, "chat_model", fake_chat_model)
    return requested


def test_learn_writes_a_spec_that_replays_the_examples(
    tmp_path: Path, local_model: list[str | None]
) -> None:
    november, december = make_pair(tmp_path, "november"), make_pair(tmp_path, "december")
    out = tmp_path / "spec.yaml"
    paths = [november.inputs, november.reference, december.inputs, december.reference]

    result = runner.invoke(
        app, ["learn", *map(str, paths), "-o", str(out), "--model", "openai:qwen"]
    )

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        f"Wrote {out}",
        "  4 slots: 3 rebuilt by code, 1 written by the model",
        "  Found by the search agent: north_revenue_to_date",
        "  Replayed on the examples: 6 of 6 blocks identical to the references",
    ]
    assert local_model == ["openai:qwen"]
    spec = load_spec(out)
    assert spec.output.format == "markdown"
    assert [slot.kind for slot in spec.output.slots] == ["value", "value", "text", "table"]


def test_learn_from_a_deck_points_the_spec_at_it(
    tmp_path: Path, review_template: Path, local_model: list[str | None]
) -> None:
    pair = make_pair(tmp_path, "november")
    out = tmp_path / "specs" / "spec.yaml"
    out.parent.mkdir()

    result = runner.invoke(app, ["learn", str(pair.inputs), str(review_template), "-o", str(out)])

    assert out.exists(), result.output
    assert load_spec(out).output.template == "../review_template.pptx"


def test_learn_exits_with_2_when_blocks_are_left_unlearned(
    tmp_path: Path, local_model: list[str | None]
) -> None:
    pair = make_pair(tmp_path, "november")
    text = pair.reference.read_text(encoding="utf-8")
    pair.reference.write_text(text + "\n- **Mystery**: €99.9K\n", encoding="utf-8")

    out = tmp_path / "spec.yaml"

    result = runner.invoke(app, ["learn", str(pair.inputs), str(pair.reference), "-o", str(out)])

    assert result.exit_code == 2
    assert out.exists()
    assert result.stderr == "Review No figure reproduces 'mystery' (€99.9K); it is left as it is\n"


def test_learn_needs_pairs_of_paths(tmp_path: Path, local_model: list[str | None]) -> None:
    pair = make_pair(tmp_path, "november")

    result = runner.invoke(app, ["learn", str(pair.inputs), "-o", str(tmp_path / "spec.yaml")])

    assert result.exit_code == 1
    assert "Error: give pairs of paths" in result.stderr
