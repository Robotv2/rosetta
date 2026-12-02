from pathlib import Path

import pytest
from fakes import ToolCallingChatModel
from markdown_examples import DESCRIPTION, make_pair, respond

from rosetta.examples import LearnError
from rosetta.graphs.learn import Pair, learn_spec
from rosetta.spec import StaticSlot, TableSlot, TextSlot, ValueSlot


def test_a_spec_is_learned_from_two_markdown_examples(tmp_path: Path) -> None:
    pairs = [make_pair(tmp_path, "november"), make_pair(tmp_path, "december")]
    model = ToolCallingChatModel(respond=respond)

    result = learn_spec(model, pairs)

    spec = result.spec
    assert (spec.name, spec.output.format, spec.output.template) == (
        "Sales review",
        "markdown",
        None,
    )
    assert (spec.output.language, spec.output.currency) == ("en", "EUR")
    assert [contract.role for contract in spec.inputs] == ["sales"]
    latest, to_date, comment, table = spec.output.pages[0].slots
    assert latest == ValueSlot(
        id="latest_month_revenue",
        kind="value",
        metric="latest_month_revenue",
        label="Latest month revenue",
    )
    assert isinstance(to_date, ValueSlot) and to_date.label == "North revenue to date"
    assert isinstance(comment, TextSlot)
    assert comment.instructions == DESCRIPTION["instructions"]
    assert comment.metrics == ["latest_month_revenue"]
    assert isinstance(table, TableSlot)
    assert result.searched == ["north_revenue_to_date"]
    assert result.notes == []
    assert (result.score.reproduced, result.score.total, result.score.written) == (6, 6, 2)


def test_references_must_share_a_format(tmp_path: Path) -> None:
    november, december = make_pair(tmp_path, "november"), make_pair(tmp_path, "december")
    other = tmp_path / "december.pptx"
    other.write_bytes(b"")

    with pytest.raises(LearnError, match="must share one format"):
        learn_spec(ToolCallingChatModel(respond=respond), [november, Pair(december.inputs, other)])


def test_static_slots_need_no_model(tmp_path: Path) -> None:
    pair = make_pair(tmp_path, "november")
    pair.reference.write_text("# Sales review\n\nPrepared by finance\n", encoding="utf-8")

    result = learn_spec(ToolCallingChatModel(respond=respond), [pair])

    assert result.spec.output.pages[0].slots == [
        StaticSlot(id="text", kind="static", text="Prepared by finance")
    ]
