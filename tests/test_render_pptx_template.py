from pathlib import Path

import pptx
import pytest
from pptx.dml.color import RGBColor
from pptx.shapes.base import BaseShape
from pptx.util import Pt

from rosetta.output import Block, OutputDocument, Page, TextBlock, ValueBlock
from rosetta.renderers import RenderError, render


def render_blocks(blocks: list[Block], template: Path, tmp_path: Path) -> dict[str, BaseShape]:
    path = tmp_path / "out.pptx"
    render(OutputDocument("Review", "en", [Page("", blocks)]), "pptx", path, template)
    [slide] = pptx.Presentation(str(path)).slides
    return {shape.name: shape for shape in slide.shapes}


def test_text_is_replaced_with_the_template_formatting(
    review_template: Path, tmp_path: Path
) -> None:
    shapes = render_blocks(
        [
            ValueBlock(slot="revenue", text="€8.4K", label="Revenue", target="shape:KPI 1"),
            TextBlock(
                slot="comment", text="Revenue halved.\nNorth still leads.", target="shape:Comment"
            ),
        ],
        review_template,
        tmp_path,
    )

    assert shapes["KPI 1"].text_frame.text == "€8.4K"
    kpi_font = shapes["KPI 1"].text_frame.paragraphs[0].runs[0].font
    assert (kpi_font.size, kpi_font.bold, kpi_font.color.rgb) == (
        Pt(28),
        True,
        RGBColor(0x1F, 0x4E, 0x79),
    )

    comment = shapes["Comment"].text_frame
    assert comment.text == "Revenue halved.\nNorth still leads."
    assert [paragraph.runs[0].font.size for paragraph in comment.paragraphs] == [Pt(14), Pt(14)]


def test_untouched_shapes_keep_their_content(review_template: Path, tmp_path: Path) -> None:
    shapes = render_blocks(
        [ValueBlock(slot="revenue", text="€8.4K", target="shape:KPI 1")], review_template, tmp_path
    )

    assert shapes["KPI 2"].text_frame.text == "+3.1%"
    assert shapes["Comment"].text_frame.text.startswith("Old comment")


def test_unknown_shape_lists_the_shapes_of_the_slide(review_template: Path, tmp_path: Path) -> None:
    with pytest.raises(RenderError) as error:
        render_blocks(
            [TextBlock(slot="comment", text="x", target="shape:Notes")], review_template, tmp_path
        )

    assert str(error.value) == (
        "Slot 'comment': no shape named 'Notes' on slide 1. "
        "Shapes on this slide: KPI 1, KPI 2, Comment, Regions, Trend, Visual"
    )


@pytest.mark.parametrize("target", [None, "KPI 1", "cell:A1"])
def test_targets_must_name_a_shape(
    review_template: Path, tmp_path: Path, target: str | None
) -> None:
    with pytest.raises(RenderError, match="a presentation target looks like 'shape:<name>'"):
        render_blocks(
            [TextBlock(slot="comment", text="x", target=target)], review_template, tmp_path
        )


def test_text_needs_a_shape_with_text(review_template: Path, tmp_path: Path) -> None:
    with pytest.raises(RenderError, match="Slot 'comment': shape 'Trend' does not hold text"):
        render_blocks(
            [TextBlock(slot="comment", text="x", target="shape:Trend")], review_template, tmp_path
        )


def test_template_needs_a_slide_per_page(review_template: Path, tmp_path: Path) -> None:
    page = Page("", [TextBlock(slot="comment", text="x", target="shape:Comment")])
    document = OutputDocument("Review", "en", [page, page])

    with pytest.raises(
        RenderError, match=r"review_template\.pptx has 1 slide\(s\), the output needs 2"
    ):
        render(document, "pptx", tmp_path / "out.pptx", review_template)
