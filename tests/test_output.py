import dataclasses

import pytest

from rosetta.output import ImageBlock, OutputDocument, Page, TextBlock, ValueBlock


@pytest.fixture
def document() -> OutputDocument:
    return OutputDocument(
        title="Review",
        language="en",
        pages=[
            Page("Summary", [ValueBlock(slot="revenue", text="€98.2K", label="Revenue")]),
            Page("Notes", [TextBlock(slot="comment", text="Stable.", target="shape:Comment")]),
        ],
    )


def test_blocks_are_listed_in_page_order(document: OutputDocument) -> None:
    assert [block.slot for block in document.blocks()] == ["revenue", "comment"]


def test_block_lookup_by_slot(document: OutputDocument) -> None:
    assert document.block("comment").target == "shape:Comment"

    with pytest.raises(KeyError, match="No block for slot 'margin'"):
        document.block("margin")


def test_blocks_are_immutable() -> None:
    block = TextBlock(slot="comment", text="Stable.")

    with pytest.raises(dataclasses.FrozenInstanceError):
        block.text = "Changed"  # type: ignore[misc]


def test_image_bytes_stay_out_of_repr() -> None:
    image = ImageBlock(slot="visual", name="chart", mime_type="image/png", data=b"\x89PNG")

    assert "PNG" not in repr(image)
