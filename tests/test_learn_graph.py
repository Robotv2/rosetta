from pathlib import Path

import pytest
from fakes import ToolCallingChatModel, call
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage

from rosetta.examples import LearnError
from rosetta.graphs.figure_search import SEARCH_PROMPT
from rosetta.graphs.learn import Pair, learn_spec
from rosetta.spec import StaticSlot, TableSlot, TextSlot, ValueSlot

MONTHS = {"november": ("2026-10-01", "2026-11-01"), "december": ("2026-11-01", "2026-12-01")}
REVENUE = {"november": (9000, 8100, 4800, 3600.5), "december": (4800, 3600.5, 8600, 4600)}
SHOWN = {
    "november": ("€8.4K", "€13.8K", "Revenue fell to €8.4K, the North ahead.", ("€4.8K", "€3.6K")),
    "december": (
        "€13.2K",
        "€13.4K",
        "Revenue rose to €13.2K on a new contract.",
        ("€8.6K", "€4.6K"),
    ),
}


def make_pair(root: Path, name: str) -> Pair:
    folder = root / name
    folder.mkdir()
    first, second = MONTHS[name]
    north_old, south_old, north, south = REVENUE[name]
    (folder / f"sales_{second[:7].replace('-', '_')}.csv").write_text(
        "month,region,revenue\n"
        f"{first},North,{north_old}\n{first},South,{south_old}\n"
        f"{second},North,{north}\n{second},South,{south}\n",
        encoding="utf-8",
    )
    latest, north_to_date, comment, (north_shown, south_shown) = SHOWN[name]
    reference = root / f"{name}.md"
    reference.write_text(
        "# Sales review\n\n"
        f"- **Latest month revenue**: {latest}\n"
        f"- **North revenue to date**: {north_to_date}\n\n"
        f"{comment}\n\n"
        "| region | revenue |\n| --- | --- |\n"
        f"| North | {north_shown} |\n| South | {south_shown} |\n",
        encoding="utf-8",
    )
    return Pair(folder, reference)


NORTH_TO_DATE = {
    "table": "sales",
    "filters": [{"column": "region", "op": "eq", "value": "North"}],
    "aggregations": [{"column": "revenue", "function": "sum"}],
}
DESCRIPTION = {"instructions": "Comment on the latest month revenue in one sentence.", "inputs": []}


def respond(messages: list[BaseMessage]) -> AIMessage:
    searching = isinstance(messages[0], SystemMessage) and messages[0].text == SEARCH_PROMPT
    if not searching:
        return call("TextDescription", 1, **DESCRIPTION)
    if isinstance(messages[-1], ToolMessage):
        return AIMessage("DONE")
    return call("query_table", 1, **NORTH_TO_DATE)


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
