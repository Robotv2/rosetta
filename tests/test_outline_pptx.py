from pathlib import Path

import pptx
import pytest
from pptx.util import Inches

from rosetta.outlines import OutlineError, read_outline
from rosetta.outlines.base import SlotIds
from rosetta.output import (
    ChartBlock,
    ImageBlock,
    OutputDocument,
    Page,
    TableBlock,
    TextBlock,
    ValueBlock,
)
from rosetta.renderers import render


def test_named_shapes_become_targeted_blocks(review_template: Path) -> None:
    document = read_outline(review_template)

    [page] = document.pages
    assert [(block.slot, block.target) for block in page.blocks] == [
        ("kpi_1", "shape:KPI 1"),
        ("kpi_2", "shape:KPI 2"),
        ("comment", "shape:Comment"),
        ("regions", "shape:Regions"),
        ("trend", "shape:Trend"),
        ("visual", "shape:Visual"),
    ]
    kpi, _, comment, regions, trend, visual = page.blocks
    assert kpi == TextBlock(slot="kpi_1", target="shape:KPI 1", text="€12.0K")
    assert isinstance(comment, TextBlock)
    assert comment.text == "Old comment, first line.\nOld second line.\nOld third line."
    assert regions == TableBlock(
        slot="regions",
        target="shape:Regions",
        columns=["Region", "Revenue"],
        rows=[["North", "€9.9K"]],
    )
    assert trend == ChartBlock(
        slot="trend",
        target="shape:Trend",
        chart="bar",
        categories=["Jun", "Jul"],
        series={"revenue": [1.0, 2.0]},
    )
    assert isinstance(visual, ImageBlock)
    assert visual.mime_type == "image/png"
    assert visual.data.startswith(b"\x89PNG")


def test_rendered_blocks_are_read_back_at_their_targets(
    review_template: Path, chart_png: Path, tmp_path: Path
) -> None:
    blocks = [
        ValueBlock(slot="revenue", target="shape:KPI 1", text="€8.4K"),
        TextBlock(slot="comment", target="shape:Comment", text="Down 50.9%.\nNorth leads."),
        TableBlock(
            slot="regions",
            target="shape:Regions",
            columns=["Region", "Revenue"],
            rows=[["North", "€4.8K"], ["South", "€3.6K"]],
        ),
        ChartBlock(
            slot="trend",
            target="shape:Trend",
            categories=["Oct", "Nov"],
            series={"revenue": [17.1, 8.4]},
        ),
    ]
    path = tmp_path / "out.pptx"
    render(OutputDocument("Review", "en", [Page("", blocks)]), "pptx", path, review_template)

    read = {block.target: block for block in read_outline(path).blocks()}

    assert read["shape:KPI 1"] == TextBlock(slot="kpi_1", target="shape:KPI 1", text="€8.4K")
    assert read["shape:Comment"] == TextBlock(
        slot="comment", target="shape:Comment", text="Down 50.9%.\nNorth leads."
    )
    assert isinstance(read["shape:Regions"], TableBlock)
    assert read["shape:Regions"].rows == [["North", "€4.8K"], ["South", "€3.6K"]]
    assert isinstance(read["shape:Trend"], ChartBlock)
    assert read["shape:Trend"].categories == ["Oct", "Nov"]
    assert read["shape:Trend"].series == {"revenue": [17.1, 8.4]}


def test_title_is_the_page_title_and_empty_shapes_are_skipped(tmp_path: Path) -> None:
    presentation = pptx.Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Sales review"
    slide.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(1)).name = "Empty"
    group = slide.shapes.add_group_shape()
    grouped = group.shapes.add_textbox(Inches(1), Inches(3), Inches(3), Inches(1))
    grouped.name = "Note"
    grouped.text_frame.text = "Prepared by finance"
    path = tmp_path / "titled.pptx"
    presentation.save(str(path))

    document = read_outline(path)

    assert document.title == "Sales review"
    assert document.pages[0].title == "Sales review"
    assert list(document.blocks()) == [
        TextBlock(slot="note", target="shape:Note", text="Prepared by finance")
    ]


def test_slot_ids_are_unique_identifiers() -> None:
    ids = SlotIds()

    assert [ids.new(name) for name in ["KPI 1", "KPI 1", "Comment", "1st chart", "--"]] == [
        "kpi_1",
        "kpi_1_2",
        "comment",
        "block_1st_chart",
        "block",
    ]


def test_unsupported_reference_formats_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(OutlineError, match=r"Cannot read the structure of notes\.txt"):
        read_outline(tmp_path / "notes.txt")


def test_unreadable_presentations_are_reported(tmp_path: Path) -> None:
    path = tmp_path / "broken.pptx"
    path.write_bytes(b"not a zip archive")

    with pytest.raises(OutlineError, match=r"broken\.pptx could not be read as a presentation"):
        read_outline(path)
