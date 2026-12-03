from pathlib import Path

import pytest
from fakes import ToolCallingChatModel
from markdown_examples import DESCRIPTION, make_pair, respond

from rosetta.examples import LearnError
from rosetta.graphs.learn import Pair, learn_spec, spec_name
from rosetta.output import OutputDocument, Page, TextBlock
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


def test_a_paragraph_added_in_one_example_does_not_shift_the_others(tmp_path: Path) -> None:
    november, december = make_pair(tmp_path, "november"), make_pair(tmp_path, "december")
    text = december.reference.read_text(encoding="utf-8")
    added = "A large retailer joined the customer base during the month."
    december.reference.write_text(
        text.replace("Revenue rose", f"{added}\n\nRevenue rose"), encoding="utf-8"
    )
    model = ToolCallingChatModel(respond=respond)

    result = learn_spec(model, [november, december])

    [described] = [call[-1].text for call in model.calls if "Text in each" in call[-1].text]
    assert "- december: Revenue rose to €13.2K on a new contract." in described
    assert added not in described
    assert result.notes == []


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


def page(*blocks: TextBlock, file_stem: str = "november_5") -> OutputDocument:
    """A document read from a file without a title: the reader names it after the file."""
    return OutputDocument(file_stem, "", [Page("", list(blocks))])


def test_the_spec_is_named_after_the_first_fixed_line_without_a_title() -> None:
    november = page(TextBlock(slot="kpi", text="€8.4K"), TextBlock(slot="t", text="Sales review"))
    december = page(TextBlock(slot="kpi", text="€13.2K"), TextBlock(slot="t", text="Sales review"))

    assert spec_name([november, december], Path("november_5.pptx")) == "Sales review"


def test_a_real_title_wins_and_the_file_name_comes_last() -> None:
    titled = OutputDocument("Board pack", "", [Page("", [TextBlock(slot="t", text="Draft")])])
    stem = "sales_review_2026_11"
    changing = [
        page(TextBlock(slot="t", text="Draft 1"), file_stem=stem),
        page(TextBlock(slot="t", text="Draft 2"), file_stem=stem),
    ]

    assert spec_name([titled], Path("pack_v3.pptx")) == "Board pack"
    assert spec_name(changing, Path("sales_review_2026_11.pptx")) == "sales review"
