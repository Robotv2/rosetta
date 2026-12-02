from collections.abc import Iterator
from pathlib import Path
from zipfile import BadZipFile

from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from pptx.exc import PythonPptxError
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.group import GroupShape
from pptx.shapes.picture import Picture
from pptx.shapes.shapetree import SlideShapes

from rosetta.naming import UniqueIds
from rosetta.outlines.base import OutlineError
from rosetta.output import (
    Block,
    ChartBlock,
    ChartKind,
    ImageBlock,
    OutputDocument,
    Page,
    TableBlock,
    TextBlock,
)

_LINE_CHARTS = {
    XL_CHART_TYPE.LINE,
    XL_CHART_TYPE.LINE_MARKERS,
    XL_CHART_TYPE.LINE_MARKERS_STACKED,
    XL_CHART_TYPE.LINE_MARKERS_STACKED_100,
    XL_CHART_TYPE.LINE_STACKED,
    XL_CHART_TYPE.LINE_STACKED_100,
}
_PIE_CHARTS = {XL_CHART_TYPE.PIE, XL_CHART_TYPE.PIE_EXPLODED, XL_CHART_TYPE.DOUGHNUT}


class PptxOutlineReader:
    suffix = ".pptx"

    def read(self, path: Path) -> OutputDocument:
        """Every named shape of every slide as a block, targeted by its shape name."""
        try:
            presentation = Presentation(str(path))
        except (PythonPptxError, BadZipFile, KeyError) as error:
            raise OutlineError(
                f"{path.name} could not be read as a presentation: {error}"
            ) from error
        ids = UniqueIds()
        pages = []
        for slide in presentation.slides:
            title_shape = slide.shapes.title
            title = title_shape.text_frame.text.strip() if title_shape is not None else ""
            blocks = []
            for shape in _shapes(slide.shapes):
                if title_shape is not None and shape.shape_id == title_shape.shape_id:
                    continue
                block = _block(shape, ids)
                if block is not None:
                    blocks.append(block)
            pages.append(Page(title, blocks))
        title = next((page.title for page in pages if page.title), path.stem)
        return OutputDocument(title=title, language="", pages=pages)


def _shapes(shapes: SlideShapes | GroupShape) -> Iterator[BaseShape]:
    for shape in shapes if isinstance(shapes, SlideShapes) else shapes.shapes:
        if isinstance(shape, GroupShape):
            yield from _shapes(shape)
        else:
            yield shape


def _block(shape: BaseShape, ids: UniqueIds) -> Block | None:
    target = f"shape:{shape.name}"
    if isinstance(shape, Picture):
        image = shape.image
        return ImageBlock(
            slot=ids.new(shape.name),
            target=target,
            name=shape.name,
            mime_type=image.content_type,
            data=image.blob,
        )
    if isinstance(shape, GraphicFrame) and shape.has_table:
        rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
        return TableBlock(slot=ids.new(shape.name), target=target, columns=rows[0], rows=rows[1:])
    if isinstance(shape, GraphicFrame) and shape.has_chart:
        chart = shape.chart
        series = {
            str(item.name): [float("nan") if value is None else value for value in item.values]
            for plot in chart.plots
            for item in plot.series
        }
        return ChartBlock(
            slot=ids.new(shape.name),
            target=target,
            chart=_chart_kind(chart.chart_type),
            categories=[str(category) for category in chart.plots[0].categories],
            series=series,
        )
    if shape.has_text_frame:
        text = shape.text_frame.text.replace("\x0b", "\n").strip()  # type: ignore[attr-defined]
        if text:
            return TextBlock(slot=ids.new(shape.name), target=target, text=text)
    return None


def _chart_kind(chart_type: XL_CHART_TYPE) -> ChartKind:
    if chart_type in _LINE_CHARTS:
        return "line"
    if chart_type in _PIE_CHARTS:
        return "pie"
    return "bar"
