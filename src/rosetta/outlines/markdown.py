import mimetypes
import re
from pathlib import Path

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
    ValueBlock,
)

_BULLET = re.compile(r"^[-*+] (.*)$")
_VALUE = re.compile(r"^\*\*(.+?)\*\*:\s*(.*)$")
_IMAGE = re.compile(r"^!\[(.*?)\]\((.+?)\)$")
_CHART_NOTE = re.compile(r"^\*(bar|line|pie) chart data\*$", re.IGNORECASE)
_SEPARATOR = re.compile(r"^:?-{3,}:?$")
_CELL_BORDER = re.compile(r"(?<!\\)\|")


class MarkdownOutlineReader:
    suffix = ".md"

    def read(self, path: Path) -> OutputDocument:
        """Paragraphs, bullet values, tables and images, in reading order; '##' starts a page."""
        ids = UniqueIds()
        title = ""
        pages = [Page("", [])]
        chunks = _chunks(path.read_text(encoding="utf-8"))
        index = 0
        while index < len(chunks):
            chunk = chunks[index]
            index += 1
            first = chunk[0]
            if first.startswith("# "):
                title = first[2:].strip()
            elif first.startswith("## "):
                pages.append(Page(first[3:].strip(), []))
            elif all(_BULLET.match(line) for line in chunk):
                pages[-1].blocks.extend(_bullet(line, ids) for line in chunk)
            elif all(line.startswith("|") for line in chunk):
                note = _CHART_NOTE.match(chunks[index][0]) if index < len(chunks) else None
                chart = _chart(chunk, note.group(1).lower(), ids) if note else None
                if chart is not None:
                    index += 1
                pages[-1].blocks.append(chart or _table(chunk, ids))
            elif len(chunk) == 1 and (image := _IMAGE.match(first)):
                pages[-1].blocks.append(_image(image.group(1), path.parent / image.group(2), ids))
            else:
                pages[-1].blocks.append(TextBlock(slot=ids.new("text"), text="\n".join(chunk)))
        pages = [page for page in pages if page.title or page.blocks]
        return OutputDocument(title=title or path.stem, language="", pages=pages)


def _chunks(text: str) -> list[list[str]]:
    """Groups of consecutive non-empty lines; a heading always stands alone."""
    chunks: list[list[str]] = []
    current: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.startswith("#"):
            if current:
                chunks.append(current)
            current = []
            if line.startswith("#"):
                chunks.append([line])
            continue
        current.append(line)
    if current:
        chunks.append(current)
    return chunks


def _bullet(line: str, ids: UniqueIds) -> Block:
    item = _BULLET.match(line)
    assert item is not None
    value = _VALUE.match(item.group(1))
    if value is None:
        return TextBlock(slot=ids.new("text"), text=item.group(1))
    label, text = value.groups()
    return ValueBlock(slot=ids.new(label), text=text, label=label)


def _rows(chunk: list[str]) -> list[list[str]]:
    rows = []
    for line in chunk:
        cells = _CELL_BORDER.split(line.strip())[1:-1]
        cells = [cell.strip().replace("\\|", "|") for cell in cells]
        if cells and all(_SEPARATOR.match(cell) for cell in cells):
            continue
        rows.append(cells)
    return rows


def _table(chunk: list[str], ids: UniqueIds) -> TableBlock:
    rows = _rows(chunk)
    return TableBlock(slot=ids.new("table"), columns=rows[0], rows=rows[1:])


def _chart(chunk: list[str], kind: str, ids: UniqueIds) -> ChartBlock | None:
    header, *rows = _rows(chunk)
    try:
        values = [[float(cell) for cell in row[1:]] for row in rows]
    except ValueError:
        return None
    chart: ChartKind = "line" if kind == "line" else "pie" if kind == "pie" else "bar"
    return ChartBlock(
        slot=ids.new("chart"),
        chart=chart,
        categories=[row[0] for row in rows],
        series={name: [row[i] for row in values] for i, name in enumerate(header[1:])},
    )


def _image(name: str, path: Path, ids: UniqueIds) -> ImageBlock:
    if not path.is_file():
        raise OutlineError(f"Image '{name}' points to {path}, which does not exist")
    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return ImageBlock(
        slot=ids.new(path.stem), name=name, mime_type=mime_type, data=path.read_bytes()
    )
