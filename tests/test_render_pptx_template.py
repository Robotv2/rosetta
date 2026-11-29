from pathlib import Path

import pptx
import pytest
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.shapes.base import BaseShape
from pptx.util import Pt

from rosetta.output import (
    Block,
    ChartBlock,
    ImageBlock,
    OutputDocument,
    Page,
    TableBlock,
    TextBlock,
    ValueBlock,
)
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


def table_texts(shape: BaseShape) -> list[list[str]]:
    return [[cell.text for cell in row.cells] for row in shape.table.rows]


def regions(rows: list[list[str]]) -> TableBlock:
    return TableBlock(
        slot="regions", target="shape:Regions", columns=["region", "total"], rows=rows
    )


def test_table_keeps_its_header_and_grows(review_template: Path, tmp_path: Path) -> None:
    rows = [["North", "€4.8K"], ["South", "€3.6K"], ["East", "€1.2K"], ["West", "€0.4K"]]

    shapes = render_blocks([regions(rows)], review_template, tmp_path)

    table = shapes["Regions"]
    assert table_texts(table) == [["Region", "Revenue"], *rows]
    assert table.height == sum(row.height for row in table.table.rows)


def test_table_shrinks_to_the_result(review_template: Path, tmp_path: Path) -> None:
    grown = tmp_path / "grown.pptx"
    four_rows = [["North", "1"], ["South", "2"], ["East", "3"], ["West", "4"]]
    render(
        OutputDocument("Review", "en", [Page("", [regions(four_rows)])]),
        "pptx",
        grown,
        review_template,
    )

    shapes = render_blocks([regions([["North", "€4.8K"]])], grown, tmp_path)

    assert table_texts(shapes["Regions"]) == [["Region", "Revenue"], ["North", "€4.8K"]]


def test_table_needs_enough_columns(review_template: Path, tmp_path: Path) -> None:
    block = TableBlock(
        slot="regions", target="shape:Regions", columns=["a", "b", "c"], rows=[["1", "2", "3"]]
    )

    with pytest.raises(RenderError, match="table 'Regions' has 2 columns, the result has 3"):
        render_blocks([block], review_template, tmp_path)


def test_chart_data_is_replaced_and_style_kept(review_template: Path, tmp_path: Path) -> None:
    block = ChartBlock(
        slot="trend",
        target="shape:Trend",
        chart="line",
        categories=["Sep 2026", "Oct 2026", "Nov 2026"],
        series={"revenue": [14405.0, 17106.0, 8401.5]},
    )

    shapes = render_blocks([block], review_template, tmp_path)

    chart = shapes["Trend"].chart
    assert chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
    assert list(chart.plots[0].categories) == ["Sep 2026", "Oct 2026", "Nov 2026"]
    assert list(chart.plots[0].series[0].values) == [14405.0, 17106.0, 8401.5]


@pytest.mark.parametrize(
    ("block", "message"),
    [
        (
            TableBlock(slot="regions", target="shape:KPI 1", columns=["a"], rows=[]),
            "shape 'KPI 1' is not a table",
        ),
        (
            ChartBlock(slot="trend", target="shape:Regions", categories=[], series={}),
            "shape 'Regions' is not a chart",
        ),
    ],
)
def test_shape_kind_must_match_the_block(
    review_template: Path, tmp_path: Path, block: Block, message: str
) -> None:
    with pytest.raises(RenderError, match=message):
        render_blocks([block], review_template, tmp_path)


def test_picture_is_replaced_inside_its_frame(
    review_template: Path, tmp_path: Path, chart_png: Path
) -> None:
    before = {
        shape.name: shape for shape in pptx.Presentation(str(review_template)).slides[0].shapes
    }
    block = ImageBlock(
        slot="visual",
        target="shape:Visual",
        name="chart.png",
        mime_type="image/png",
        data=chart_png.read_bytes(),
    )

    shapes = render_blocks([block], review_template, tmp_path)

    old, new = before["Visual"], shapes["Visual"]
    assert new.image.blob == chart_png.read_bytes()
    assert (new.left, new.width) == (old.left, old.width)
    assert new.height == old.height // 2
    assert new.top == old.top + (old.height - new.height) // 2
    assert list(shapes) == ["KPI 1", "KPI 2", "Comment", "Regions", "Trend", "Visual"]


def test_full_document_fills_every_shape(
    review_template: Path, tmp_path: Path, sample_document: OutputDocument
) -> None:
    path = tmp_path / "review.pptx"

    render(sample_document, "pptx", path, review_template)

    [slide] = pptx.Presentation(str(path)).slides
    shapes = {shape.name: shape for shape in slide.shapes}
    assert shapes["KPI 1"].text_frame.text == "€8.4K"
    assert shapes["KPI 2"].text_frame.text == "-50.9%"
    assert table_texts(shapes["Regions"])[1] == ["North", "€4.8K"]
    assert list(shapes["Trend"].chart.plots[0].categories)[-1] == "Nov 2026"
    assert shapes["Visual"].image.content_type == "image/png"


def test_picture_needs_a_picture_shape(review_template: Path, tmp_path: Path) -> None:
    block = ImageBlock(
        slot="visual", target="shape:Comment", name="x.png", mime_type="image/png", data=b""
    )

    with pytest.raises(RenderError, match="shape 'Comment' is not a picture"):
        render_blocks([block], review_template, tmp_path)
