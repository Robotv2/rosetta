import mimetypes
from itertools import groupby
from pathlib import Path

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


class MarkdownRenderer:
    suffix = ".md"

    def render(self, document: OutputDocument, path: Path, template: Path | None = None) -> None:
        if template is not None:
            raise RenderError("Markdown output does not use a template")
        assets = path.parent / f"{path.stem}_assets"
        chunks = [f"# {document.title}"]
        for page in document.pages:
            if page.title and page.title != document.title:
                chunks.append(f"## {page.title}")
            for is_value, group in groupby(
                page.blocks, key=lambda block: isinstance(block, ValueBlock)
            ):
                blocks = list(group)
                if is_value:
                    chunks.append("\n".join(_value(block) for block in blocks))
                else:
                    chunks.extend(_chunk(block, assets) for block in blocks)
        path.write_text("\n\n".join(chunks) + "\n", encoding="utf-8", newline="\n")


def _value(block: Block) -> str:
    assert isinstance(block, ValueBlock)
    return f"- **{block.label}**: {block.text}" if block.label else f"- {block.text}"


def _chunk(block: Block, assets: Path) -> str:
    match block:
        case TextBlock():
            return block.text
        case TableBlock():
            return markdown_table(block.columns, block.rows)
        case ChartBlock():
            columns = ["", *block.series]
            rows = [
                [category, *(_number(values[index]) for values in block.series.values())]
                for index, category in enumerate(block.categories)
            ]
            return f"{markdown_table(columns, rows)}\n\n*{block.chart.capitalize()} chart data*"
        case ImageBlock():
            assets.mkdir(parents=True, exist_ok=True)
            extension = mimetypes.guess_extension(block.mime_type) or ".bin"
            (assets / f"{block.slot}{extension}").write_bytes(block.data)
            return f"![{block.name}]({assets.name}/{block.slot}{extension})"
    raise RenderError(f"Cannot render {type(block).__name__} as Markdown")


def markdown_table(columns: list[str], rows: list[list[str]]) -> str:
    lines = [_row(columns), _row(["---"] * len(columns))]
    lines += [_row(row) for row in rows]
    return "\n".join(lines)


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)
