from pathlib import Path
from typing import get_args

import pptx
import pytest
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.base import BaseShape

from rosetta.output import OutputDocument
from rosetta.renderers import RENDERERS, render
from rosetta.spec import OutputFormat


def shapes_by_kind(path: Path) -> dict[str, list[BaseShape]]:
    [slide] = pptx.Presentation(str(path)).slides
    kinds: dict[str, list[BaseShape]] = {"text": [], "table": [], "chart": [], "picture": []}
    for shape in slide.shapes:
        if shape.has_chart:
            kinds["chart"].append(shape)
        elif shape.has_table:
            kinds["table"].append(shape)
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            kinds["picture"].append(shape)
        elif shape.has_text_frame:
            kinds["text"].append(shape)
    return kinds


def test_every_spec_format_has_a_renderer() -> None:
    assert set(RENDERERS) == set(get_args(OutputFormat))


def test_presentation_without_template(tmp_path: Path, sample_document: OutputDocument) -> None:
    path = tmp_path / "review.pptx"

    render(sample_document, "pptx", path)

    presentation = pptx.Presentation(str(path))
    assert len(presentation.slides) == 1
    assert presentation.slides[0].shapes.title.text == "November 2026"
    kinds = shapes_by_kind(path)
    texts = [shape.text_frame.text for shape in kinds["text"]]
    assert "Revenue\n€8.4K" in texts
    assert "vs October\n-50.9%" in texts
    assert "Revenue halved.\nNorth still leads." in texts

    [table] = [shape.table for shape in kinds["table"]]
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["region", "revenue"],
        ["North", "€4.8K"],
        ["South", "€3.6K"],
        ["East", "€1.2K"],
        ["West", "€0.4K"],
    ]

    [chart] = [shape.chart for shape in kinds["chart"]]
    assert chart.chart_type == XL_CHART_TYPE.LINE_MARKERS
    assert list(chart.plots[0].categories) == ["Sep 2026", "Oct 2026", "Nov 2026"]
    assert list(chart.plots[0].series[0].values) == [14405.0, 17106.0, 8401.5]

    [picture] = kinds["picture"]
    assert picture.width / picture.height == pytest.approx(2.0, rel=0.01)


def test_value_tiles_sit_above_the_other_blocks(
    tmp_path: Path, sample_document: OutputDocument
) -> None:
    path = tmp_path / "review.pptx"

    render(sample_document, "pptx", path)

    kinds = shapes_by_kind(path)
    tiles = [
        shape
        for shape in kinds["text"]
        if "€8.4K" in shape.text_frame.text or "-50.9%" in shape.text_frame.text
    ]
    others = kinds["table"] + kinds["chart"] + kinds["picture"]
    assert len({tile.top for tile in tiles}) == 1
    assert all(other.top > tiles[0].top + tiles[0].height for other in others)
