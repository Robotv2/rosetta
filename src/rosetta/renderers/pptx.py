import copy
import io
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PIL import Image as PILImage
from pptx import Presentation
from pptx.chart.data import CategoryChartData, ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.oxml.ns import qn
from pptx.presentation import Presentation as PresentationType
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.picture import Picture
from pptx.slide import Slide
from pptx.text.text import TextFrame
from pptx.util import Emu, Inches, Length, Pt

from rosetta.output import (
    Block,
    ChartBlock,
    ImageBlock,
    OutputDocument,
    TableBlock,
    TextBlock,
    ValueBlock,
)
from rosetta.renderers.base import RenderError

_CHART_TYPES = {
    "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "line": XL_CHART_TYPE.LINE_MARKERS,
    "pie": XL_CHART_TYPE.PIE,
}
_TITLE_ONLY_LAYOUT = 5
_SLIDE_WIDTH = Inches(13.333)
_SLIDE_HEIGHT = Inches(7.5)
_MARGIN = Inches(0.5)
_GAP = Inches(0.3)
_CONTENT_TOP = Inches(1.5)
_TILE_HEIGHT = Inches(1.2)
_ROW_HEIGHT = Inches(0.4)
_MUTED = RGBColor(0x6B, 0x72, 0x80)
_EXTRA_RUN_TAGS = {qn("a:r"), qn("a:br"), qn("a:fld")}


@dataclass(frozen=True)
class _Box:
    left: Length
    top: Length
    width: Length
    height: Length


class PptxRenderer:
    suffix = ".pptx"

    def render(self, document: OutputDocument, path: Path, template: Path | None = None) -> None:
        if template is None:
            presentation = _from_scratch(document)
        else:
            presentation = _fill_template(document, template)
        presentation.save(str(path))


def _fill_template(document: OutputDocument, template: Path) -> PresentationType:
    """Copy the template and replace only the content of the targeted shapes."""
    presentation = Presentation(str(template))
    slides = list(presentation.slides)
    if len(slides) < len(document.pages):
        raise RenderError(
            f"{template.name} has {len(slides)} slide(s), the output needs {len(document.pages)}"
        )
    for number, (page, slide) in enumerate(zip(document.pages, slides, strict=False), start=1):
        shapes = {shape.name: shape for shape in slide.shapes}
        for block in page.blocks:
            shape = _target_shape(block, shapes, number)
            _fill(slide, shape, block)
    return presentation


def _target_shape(block: Block, shapes: dict[str, BaseShape], number: int) -> BaseShape:
    target = block.target or ""
    if not target.startswith("shape:"):
        raise RenderError(
            f"Slot '{block.slot}': a presentation target looks like 'shape:<name>', got {target!r}"
        )
    name = target.removeprefix("shape:")
    if name not in shapes:
        raise RenderError(
            f"Slot '{block.slot}': no shape named '{name}' on slide {number}. "
            f"Shapes on this slide: {', '.join(shapes)}"
        )
    return shapes[name]


def _fill(slide: Slide, shape: BaseShape, block: Block) -> None:
    match block:
        case TextBlock() | ValueBlock():
            if not isinstance(shape, Shape) or not shape.has_text_frame:
                raise RenderError(f"Slot '{block.slot}': shape '{shape.name}' does not hold text")
            _replace_text(shape.text_frame, block.text)
        case TableBlock():
            if not isinstance(shape, GraphicFrame) or not shape.has_table:
                raise RenderError(f"Slot '{block.slot}': shape '{shape.name}' is not a table")
            _fill_table(shape, block)
        case ChartBlock():
            if not isinstance(shape, GraphicFrame) or not shape.has_chart:
                raise RenderError(f"Slot '{block.slot}': shape '{shape.name}' is not a chart")
            shape.chart.replace_data(_chart_data(block))
        case ImageBlock():
            if not isinstance(shape, Picture):
                raise RenderError(f"Slot '{block.slot}': shape '{shape.name}' is not a picture")
            _replace_picture(slide, shape, block)
        case _:
            raise RenderError(
                f"Slot '{block.slot}': {type(block).__name__} cannot fill a template yet"
            )


def _fill_table(shape: GraphicFrame, block: TableBlock) -> None:
    """Keep the template's header row, then one row per result row, styled like the last one."""
    table = shape.table
    if len(table.columns) < len(block.columns):
        raise RenderError(
            f"Slot '{block.slot}': table '{shape.name}' has {len(table.columns)} columns, "
            f"the result has {len(block.columns)}"
        )
    rows = table._tbl.tr_lst
    needed = len(block.rows) + 1
    while len(rows) < needed:
        rows[-1].addnext(copy.deepcopy(rows[-1]))
        rows = table._tbl.tr_lst
    for extra in rows[needed:]:
        table._tbl.remove(extra)
    for row, values in zip(list(table.rows)[1:], block.rows, strict=True):
        for index, cell in enumerate(row.cells):
            _replace_text(cell.text_frame, values[index] if index < len(values) else "")
    shape.height = Emu(sum(row.height for row in table.rows))


def _replace_picture(slide: Slide, shape: Picture, block: ImageBlock) -> None:
    box = _Box(Emu(shape.left), Emu(shape.top), Emu(shape.width), Emu(shape.height))
    fitted = _fit(box, block.data)
    picture = slide.shapes.add_picture(
        io.BytesIO(block.data), fitted.left, fitted.top, fitted.width, fitted.height
    )
    picture.name = shape.name
    old = shape._element
    old.addprevious(picture._element)
    old.getparent().remove(old)


def _replace_text(frame: TextFrame, text: str) -> None:
    """Replace the text but keep the first paragraph's and first run's formatting."""
    first = frame.paragraphs[0]._p
    for paragraph in frame.paragraphs[1:]:
        frame._txBody.remove(paragraph._p)
    lines = text.split("\n")
    last = first
    for _ in lines[1:]:
        clone = copy.deepcopy(first)
        last.addnext(clone)
        last = clone
    for paragraph, line in zip(frame.paragraphs, lines, strict=True):
        runs = paragraph.runs
        if not runs:
            paragraph.text = line
            continue
        runs[0].text = line
        for element in list(paragraph._p):
            if element.tag in _EXTRA_RUN_TAGS and element is not runs[0]._r:
                paragraph._p.remove(element)


def _from_scratch(document: OutputDocument) -> PresentationType:
    presentation = Presentation()
    presentation.slide_width = _SLIDE_WIDTH
    presentation.slide_height = _SLIDE_HEIGHT
    for page in document.pages:
        slide = presentation.slides.add_slide(presentation.slide_layouts[_TITLE_ONLY_LAYOUT])
        if slide.shapes.title is not None:
            slide.shapes.title.text = page.title or document.title
        _lay_out(slide, page.blocks)
    return presentation


def _lay_out(slide: Slide, blocks: list[Block]) -> None:
    """Indicator tiles in a row at the top, then the other blocks side by side."""
    width = _SLIDE_WIDTH - 2 * _MARGIN
    values = [block for block in blocks if isinstance(block, ValueBlock)]
    others = [block for block in blocks if not isinstance(block, ValueBlock)]
    top: int = _CONTENT_TOP
    for value, box in zip(values, _columns(top, width, _TILE_HEIGHT, len(values)), strict=True):
        _add_tile(slide, value, box)
    if values:
        top += _TILE_HEIGHT + _GAP
    height = _SLIDE_HEIGHT - top - _MARGIN
    for other, box in zip(others, _columns(top, width, height, len(others)), strict=True):
        _add_block(slide, other, box)


def _columns(top: int, width: int, height: int, count: int) -> list[_Box]:
    if count == 0:
        return []
    column = (width - _GAP * (count - 1)) // count
    return [
        _Box(Emu(_MARGIN + index * (column + _GAP)), Emu(top), Emu(column), Emu(height))
        for index in range(count)
    ]


def _add_tile(slide: Slide, block: ValueBlock, box: _Box) -> None:
    frame = slide.shapes.add_textbox(box.left, box.top, box.width, box.height).text_frame
    frame.word_wrap = True
    _set_text(frame, f"{block.label}\n{block.text}")
    label, value = frame.paragraphs[0].runs[0].font, frame.paragraphs[1].runs[0].font
    label.size, label.color.rgb = Pt(14), _MUTED
    value.size, value.bold = Pt(32), True


def _add_block(slide: Slide, block: Block, box: _Box) -> None:
    match block:
        case TextBlock():
            frame = slide.shapes.add_textbox(box.left, box.top, box.width, box.height).text_frame
            frame.word_wrap = True
            _set_text(frame, block.text)
            for paragraph in frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(16)
        case TableBlock():
            rows = len(block.rows) + 1
            height = Emu(_ROW_HEIGHT * rows)
            shape = slide.shapes.add_table(
                rows, len(block.columns), box.left, box.top, box.width, height
            )
            for row_index, cells in enumerate([block.columns, *block.rows]):
                for column_index, text in enumerate(cells):
                    shape.table.cell(row_index, column_index).text = text
        case ChartBlock():
            graphic = slide.shapes.add_chart(
                _CHART_TYPES[block.chart],
                box.left,
                box.top,
                box.width,
                box.height,
                _chart_data(block),
            )
            chart = graphic.chart  # type: ignore[attr-defined]
            chart.has_legend = block.chart == "pie" or len(block.series) > 1
            if chart.has_legend:
                chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                chart.legend.include_in_layout = False
        case ImageBlock():
            fitted = _fit(box, block.data)
            slide.shapes.add_picture(
                io.BytesIO(block.data), fitted.left, fitted.top, fitted.width, fitted.height
            )
        case _:
            raise RenderError(f"Cannot render {type(block).__name__} in a presentation")


def _set_text(frame: TextFrame, text: str) -> None:
    lines = text.split("\n")
    frame.text = lines[0]
    for line in lines[1:]:
        frame.add_paragraph().text = line


def _chart_data(block: ChartBlock) -> ChartData:
    data = CategoryChartData()
    data.categories = block.categories
    for name, values in block.series.items():
        data.add_series(name, values)
    return cast(ChartData, data)


def _fit(box: _Box, data: bytes) -> _Box:
    """Largest box with the image's proportions, centred in the given box."""
    with PILImage.open(io.BytesIO(data)) as picture:
        width, height = picture.size
    scale = min(box.width / width, box.height / height)
    fitted_width, fitted_height = int(width * scale), int(height * scale)
    return _Box(
        Emu(box.left + (box.width - fitted_width) // 2),
        Emu(box.top + (box.height - fitted_height) // 2),
        Emu(fitted_width),
        Emu(fitted_height),
    )
