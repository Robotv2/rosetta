from dataclasses import replace
from pathlib import Path

from fakes import ToolCallingChatModel
from langchain_core.messages import AIMessage, HumanMessage
from sales_examples import example

from rosetta.classify import Layout, TextDraft, classify
from rosetta.describe import describe_messages, describe_text, max_chars
from rosetta.documents import Document
from rosetta.examples import Example
from rosetta.figures import locales_for
from rosetta.output import TextBlock
from rosetta.search import find_obvious

NOVEMBER = [9000, 8100, 4800, 3600.5]
DECEMBER = [4800, 3600.5, 8600, 4600]


def examples() -> list[Example]:
    memo = Document(
        "board_memo", Path("board_memo.docx"), "docx", ["A new   laptop contract\nwas signed."]
    )
    items = [
        example(
            "november",
            NOVEMBER,
            [
                TextBlock(slot="kpi", text="€8.4K"),
                TextBlock(slot="comment", text="Revenue fell to €8.4K."),
            ],
        ),
        example(
            "december",
            DECEMBER,
            [
                TextBlock(slot="kpi", text="€13.2K"),
                TextBlock(slot="comment", text="Revenue rose to €13.2K after a new contract."),
            ],
            ("2026-11-01", "2026-12-01"),
        ),
    ]
    return [
        replace(item, bound=replace(item.bound, documents={"board_memo": memo})) for item in items
    ]


def draft_and_layout(items: list[Example]) -> tuple[TextDraft, Layout]:
    layout = classify(
        items, find_obvious(items, ["kpi", "comment"], locales_for(i.reference for i in items))
    )
    [draft] = [slot for slot in layout.pages[0].slots if isinstance(slot, TextDraft)]
    return draft, layout


def test_the_model_describes_the_text_and_picks_its_documents() -> None:
    items = examples()
    draft, layout = draft_and_layout(items)
    answer = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "TextDescription",
                "args": {
                    "instructions": "Comment on the revenue of the latest month in one sentence.",
                    "inputs": ["board_memo", "unknown", "board_memo"],
                },
                "id": "call_1",
            }
        ],
    )
    model = ToolCallingChatModel(respond=lambda messages: answer)

    slot = describe_text(model, draft, items, layout)

    assert slot.id == "comment"
    assert slot.instructions == "Comment on the revenue of the latest month in one sentence."
    assert slot.metrics == ["kpi"]
    assert slot.inputs == ["board_memo"]
    assert slot.max_chars == 60


def test_the_messages_show_texts_figures_and_documents() -> None:
    items = examples()
    draft, layout = draft_and_layout(items)

    human = describe_messages(draft, items, layout)[1]

    assert isinstance(human, HumanMessage)
    assert human.text == (
        "Text in each example:\n"
        "- november: Revenue fell to €8.4K.\n"
        "- december: Revenue rose to €13.2K after a new contract.\n"
        "\n"
        "Figures it cites, as shown in each example:\n"
        "- kpi: €8.4K (november) | €13.2K (december)\n"
        "\n"
        "Documents of example 'november':\n"
        "- board_memo: A new laptop contract was signed."
    )


def test_length_limits_leave_room_above_the_longest_text() -> None:
    assert max_chars(["x" * 100, "x" * 41]) == 120
    assert max_chars(["x" * 9]) == 20
