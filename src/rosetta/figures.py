import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, model_validator

from rosetta.catalog import TableCatalog
from rosetta.examples import Example
from rosetta.formatting import ValueFormat, format_value
from rosetta.metrics import evaluate_metrics
from rosetta.output import Block, ChartBlock, OutputDocument, TableBlock, TextBlock, ValueBlock
from rosetta.profiling import format_value as format_raw
from rosetta.query import QueryError, TableQuery
from rosetta.spec import Formula, Metric

LANGUAGES = ("en", "fr", "de", "es", "it", "nl", "pt")
CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "¥": "JPY", "CHF": "CHF"}

# Simplest first: when several formats read the same, the first one is kept. A signed percent
# comes before a plain one because a negative change reads the same in both.
FORMATS: tuple[ValueFormat | None, ...] = (
    None,
    "integer",
    "number",
    "percent_signed",
    "percent",
    "currency",
    "compact",
    "compact_currency",
    "month",
    "date",
)

Locale = tuple[str, str]
ColumnFormats = tuple[frozenset[ValueFormat | None], ...]

_SPACES = re.compile(r"[\s" + chr(0xA0) + chr(0x202F) + "]+")


class InlineFormula(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["pct_change", "difference", "ratio"]
    value: TableQuery
    base: TableQuery


class Candidate(BaseModel):
    """A figure proposed to reproduce part of a reference: a query, or a formula over two."""

    model_config = ConfigDict(extra="forbid")

    query: TableQuery | None = None
    formula: InlineFormula | None = None

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.query is None) == (self.formula is None):
            raise ValueError("Give exactly one of 'query' or 'formula'")
        return self

    def metrics(self, name: str) -> list[Metric]:
        """The spec metrics that compute this figure under the given name."""
        if self.query is not None:
            return [Metric(name=name, query=self.query)]
        assert self.formula is not None
        value, base = f"{name}_value", f"{name}_base"
        return [
            Metric(name=value, query=self.formula.value),
            Metric(name=base, query=self.formula.base),
            Metric(name=name, formula=Formula(op=self.formula.op, value=value, base=base)),
        ]

    def compute(self, tables: TableCatalog) -> pd.DataFrame:
        return evaluate_metrics(self.metrics("figure"), tables)["figure"]


@dataclass(frozen=True)
class FigureCheck:
    """How a candidate fares on every example, and the displays that reproduce all of them."""

    slot: str
    fits: dict[Locale, ColumnFormats]
    lines: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.fits)

    def report(self) -> str:
        verdict = "MATCH on every example." if self.ok else "NO MATCH."
        return "\n".join([*self.lines, verdict])


def locales_for(references: Iterable[OutputDocument]) -> list[Locale]:
    texts = " ".join(_texts(references))
    currencies = [code for symbol, code in CURRENCY_SYMBOLS.items() if symbol in texts]
    return [(language, currency) for language in LANGUAGES for currency in currencies or ["EUR"]]


def check_figure(
    candidate: Candidate, examples: Sequence[Example], slot: str, locales: Sequence[Locale]
) -> FigureCheck:
    """Compute the candidate on every example and compare it with the reference block."""
    fits: dict[Locale, ColumnFormats] | None = None
    lines = []
    for example in examples:
        try:
            block = example.reference.block(slot)
        except KeyError:
            lines.append(f"{example.name}: the reference has no block '{slot}'")
            fits = {}
            continue
        try:
            result = candidate.compute(example.bound.tables)
        except (QueryError, ValueError) as error:
            lines.append(f"{example.name}: {error}")
            fits = {}
            continue
        found, problem = fit(result, block, locales)
        verdict = "match" if found else f"no match, {problem}"
        lines.append(
            f"{example.name}: computed {_show_frame(result)}; reference {describe_block(block)}; "
            f"{verdict}"
        )
        fits = found if fits is None else intersect_fits(fits, found)
    return FigureCheck(slot, fits or {}, lines)


def fit(
    result: pd.DataFrame, block: Block, locales: Sequence[Locale]
) -> tuple[dict[Locale, ColumnFormats], str]:
    """Displays of the result, by locale and column, that read exactly like the block."""
    match block:
        case TextBlock() | ValueBlock():
            if result.shape != (1, 1):
                return {}, f"a single value is needed, got {result.shape[0]}x{result.shape[1]}"
            return _fit_cells(result, [[block.text]], locales), "no display gives this text"
        case TableBlock():
            expected = (len(block.rows), len(block.columns))
            if result.shape != expected:
                return {}, f"the table has {expected[0]}x{expected[1]} cells"
            return _fit_cells(result, block.rows, locales), "some cells read differently"
        case ChartBlock():
            values = list(block.series.values())
            numeric = result.iloc[:, 1:]
            if len(result) != len(block.categories) or numeric.shape[1] != len(values):
                return {}, (
                    f"the chart has {len(block.categories)} categories and {len(values)} series"
                )
            for position, expected_values in enumerate(values):
                actual = numeric.iloc[:, position]
                if not all(_close(a, b) for a, b in zip(actual, expected_values, strict=True)):
                    return {}, f"series {position + 1} has other values"
            categories = result.iloc[:, [0]]
            labels = [[category] for category in block.categories]
            cells = _fit_cells(categories, labels, locales)
            numbers = frozenset[ValueFormat | None]({None})
            return (
                {
                    locale: (formats[0], *[numbers] * len(values))
                    for locale, formats in cells.items()
                },
                "the categories read differently",
            )
    return {}, f"{type(block).__name__} cannot hold a figure"


def _fit_cells(
    frame: pd.DataFrame, rows: list[list[str]], locales: Sequence[Locale]
) -> dict[Locale, ColumnFormats]:
    fits = {}
    for locale in locales:
        columns = []
        for index in range(frame.shape[1]):
            cells = [(frame.iat[row, index], rows[row][index]) for row in range(len(rows))]
            formats = frozenset(
                style
                for style in FORMATS
                if all(_reads_as(value, style, locale, text) for value, text in cells)
            )
            if not formats:
                break
            columns.append(formats)
        else:
            fits[locale] = tuple(columns)
    return fits


def _reads_as(value: Any, style: ValueFormat | None, locale: Locale, text: str) -> bool:
    try:
        shown = format_raw(value) if style is None else format_value(value, style, *locale)
    except (ValueError, TypeError, OverflowError):
        return False
    return _normalize(shown) == _normalize(text)


def _normalize(text: str) -> str:
    return _SPACES.sub("", text).replace(chr(0x2212), "-").casefold()


def intersect_fits(
    left: dict[Locale, ColumnFormats], right: dict[Locale, ColumnFormats]
) -> dict[Locale, ColumnFormats]:
    common = {}
    for locale in left.keys() & right.keys():
        columns = tuple(a & b for a, b in zip(left[locale], right[locale], strict=True))
        if all(columns):
            common[locale] = columns
    return common


def _close(actual: Any, expected: float) -> bool:
    try:
        return math.isclose(float(actual), expected, rel_tol=1e-6, abs_tol=1e-9)
    except (TypeError, ValueError):
        return False


def _show_frame(frame: pd.DataFrame) -> str:
    if frame.shape == (1, 1):
        return format_raw(frame.iat[0, 0])
    rows = " | ".join(", ".join(format_raw(value) for value in row) for row in frame.head(5).values)
    more = f" | ... {len(frame) - 5} more" if len(frame) > 5 else ""
    return f"{frame.shape[0]}x{frame.shape[1]}: {rows}{more}"


def describe_block(block: Block) -> str:
    match block:
        case TextBlock() | ValueBlock():
            return repr(block.text)
        case TableBlock():
            return f"{len(block.rows)}x{len(block.columns)}: " + " | ".join(
                ", ".join(row) for row in block.rows[:5]
            )
        case ChartBlock():
            series = "; ".join(f"{name} {values}" for name, values in block.series.items())
            return f"chart {block.categories} {series}"
    return type(block).__name__


def _texts(references: Iterable[OutputDocument]) -> list[str]:
    texts = []
    for reference in references:
        for block in reference.blocks():
            if isinstance(block, TextBlock | ValueBlock):
                texts.append(block.text)
            elif isinstance(block, TableBlock):
                texts += [cell for row in block.rows for cell in row]
    return texts
