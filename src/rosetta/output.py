from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

ChartKind = Literal["bar", "line", "pie"]


@dataclass(frozen=True, kw_only=True)
class TextBlock:
    slot: str
    target: str | None = None
    text: str


@dataclass(frozen=True, kw_only=True)
class ValueBlock:
    slot: str
    target: str | None = None
    text: str
    label: str = ""


@dataclass(frozen=True, kw_only=True)
class TableBlock:
    slot: str
    target: str | None = None
    columns: list[str]
    rows: list[list[str]]


@dataclass(frozen=True, kw_only=True)
class ChartBlock:
    slot: str
    target: str | None = None
    chart: ChartKind = "bar"
    categories: list[str]
    series: dict[str, list[float]]


@dataclass(frozen=True, kw_only=True)
class ImageBlock:
    slot: str
    target: str | None = None
    name: str
    mime_type: str
    data: bytes = field(repr=False)


Block = TextBlock | ValueBlock | TableBlock | ChartBlock | ImageBlock


@dataclass(frozen=True)
class Page:
    title: str
    blocks: list[Block]


@dataclass(frozen=True)
class OutputDocument:
    """Format-independent content of an output, filled by the spec and drawn by a renderer."""

    title: str
    language: str
    pages: list[Page]

    def blocks(self) -> Iterator[Block]:
        for page in self.pages:
            yield from page.blocks

    def block(self, slot: str) -> Block:
        for candidate in self.blocks():
            if candidate.slot == slot:
                return candidate
        raise KeyError(f"No block for slot '{slot}'")
