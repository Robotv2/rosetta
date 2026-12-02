import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from rosetta.catalog import TableCatalog
from rosetta.examples import Example
from rosetta.expressions import names_in, rename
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

_DATE = re.compile(r"^\d{4}-\d{2}(-\d{2})?")
_SPACES = re.compile(r"[\s" + chr(0xA0) + chr(0x202F) + "]+")


class InlineExpression(BaseModel):
    """Arithmetic over named figures, each computed by its own query."""

    model_config = ConfigDict(extra="forbid")

    expression: str = Field(
        description="Arithmetic over the names in 'figures', e.g. '(revenue - cost) / revenue'."
    )
    figures: dict[str, TableQuery] = Field(
        description="Each name used in the expression, with the query computing its value."
    )

    @model_validator(mode="after")
    def _names_match(self) -> Self:
        used = set(names_in(self.expression))
        if used != set(self.figures):
            missing = sorted(used - set(self.figures))
            unused = sorted(set(self.figures) - used)
            raise ValueError(
                f"Every name of the expression needs a query in 'figures' (missing: {missing}, "
                f"unused: {unused})"
            )
        for key in self.figures:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                raise ValueError(f"Figure names are lowercase identifiers, got '{key}'")
        return self


class Candidate(BaseModel):
    """A figure proposed to reproduce part of a reference: a query, or an expression over some."""

    model_config = ConfigDict(extra="forbid")

    query: TableQuery | None = None
    formula: InlineExpression | None = None

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.query is None) == (self.formula is None):
            raise ValueError("Give exactly one of 'query' or 'formula'")
        return self

    def metrics(self, name: str) -> list[Metric]:
        """The spec metrics that compute this figure under the given name, operands first."""
        if self.query is not None:
            return [Metric(name=name, query=self.query)]
        assert self.formula is not None
        names = {key: f"{name}_{key}" for key in self.formula.figures}
        operands = [
            Metric(name=names[key], query=query) for key, query in self.formula.figures.items()
        ]
        expression = rename(self.formula.expression, names)
        return [*operands, Metric(name=name, formula=Formula(expression=expression))]

    def compute(self, tables: TableCatalog) -> pd.DataFrame:
        return evaluate_metrics(self.metrics("figure"), tables)["figure"]


@dataclass(frozen=True)
class FigureCheck:
    """How a candidate fares on every example, and the displays that reproduce all of them."""

    slot: str
    fits: dict[Locale, ColumnFormats]
    lines: list[str] = field(default_factory=list)
    advice: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.fits)

    def report(self) -> str:
        verdict = "MATCH on every example." if self.ok else "NO MATCH."
        return "\n".join([*self.lines, *([self.advice] if self.advice else []), verdict])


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
    advice = ""
    language = locales[0][0] if locales else "en"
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
        if not found and not advice:
            advice = advise(candidate, result, block, example.bound.tables, language)
        verdict = "match" if found else f"no match, {problem}"
        lines.append(
            f"{example.name}: computed {_show_frame(result)}; reference {describe_block(block)}; "
            f"{verdict}"
        )
        fits = found if fits is None else intersect_fits(fits, found)
    fixed = [] if fits else fixed_dates(candidate)
    if fixed:
        hint = (
            f"Fixed dates ({', '.join(fixed)}) only fit one example: use '@latest', '@previous' "
            "or '@latest-N', also inside an 'in' list."
        )
        advice = f"{advice} {hint}".strip()
    return FigureCheck(slot, fits or {}, lines, advice)


def fixed_dates(candidate: Candidate) -> list[str]:
    """Dates written as such in the filters of a candidate, which no later file will share."""
    queries = [candidate.query] if candidate.query is not None else []
    if candidate.formula is not None:
        queries += list(candidate.formula.figures.values())
    queries += [query.source for query in queries if query.source is not None]
    values = [
        value
        for query in queries
        for condition in query.filters
        for value in (condition.value if isinstance(condition.value, list) else [condition.value])
    ]
    return list(dict.fromkeys(str(v) for v in values if isinstance(v, str) and _DATE.match(v)))


def advise(
    candidate: Candidate,
    result: pd.DataFrame,
    block: Block,
    tables: TableCatalog,
    language: str,
) -> str:
    """What to change when the result does not have the shape of the block."""
    query = candidate.query
    rows, columns = result.shape
    if query is None:
        return ""
    if isinstance(block, TextBlock | ValueBlock):
        if rows == 0:
            return "Your filters leave no row."
        if rows > 1 and query.group_by:
            return (
                f"This block shows one value: remove group_by ({', '.join(query.group_by)}) "
                f"to add up these rows, or filter {query.group_by[0]} down to one row."
            )
        if rows > 1 and not query.aggregations:
            return "This block shows one value: add an aggregation such as sum, mean or count."
        if columns > 1:
            return "This block shows one value: keep a single aggregation."
        return ""
    if not isinstance(block, TableBlock | ChartBlock):
        return ""
    labels = [row[0] for row in block.rows] if isinstance(block, TableBlock) else block.categories
    if rows == len(labels):
        if isinstance(block, TableBlock) and columns != len(block.columns):
            return f"This block has {len(block.columns)} columns, your result has {columns}."
        return ""
    if not query.group_by and query.table is not None:
        column = _label_column(labels, tables.get(query.table).frame, language)
        if column is None:
            return f"This block has {len(labels)} rows: group the rows with group_by."
        return (
            f"This block has one row per value of '{column}' ({_listed(labels)}): "
            f"add group_by: [{column}]."
        )
    shown = [_readings(value, language) for value in result.iloc[:, 0]]
    head = f"Your result has {rows} rows, the block {len(labels)}"
    extra = [
        format_raw(value)
        for value, readings in zip(result.iloc[:, 0], shown, strict=True)
        if not readings & set(labels)
    ]
    if rows > len(labels) and extra:
        return f"{head}: {_listed(extra)} not in the block, filter them out."
    missing = [label for label in labels if not any(label in readings for readings in shown)]
    if rows < len(labels) and missing:
        return f"{head}: the block also shows {_listed(missing)}."
    return f"{head}."


def _label_column(labels: list[str], frame: pd.DataFrame, language: str) -> str | None:
    """The column whose values, as displayed, include every label of the block."""
    wanted = set(labels)
    for column in frame.columns:
        values = frame[column].dropna().unique()[:1000]
        displayed = set().union(*(_readings(value, language) for value in values))
        if wanted <= displayed:
            return str(column)
    return None


def _readings(value: Any, language: str) -> set[str]:
    """How a row label may appear in a document: as stored, or as a month or a date."""
    readings = {format_raw(value)}
    for style in ("month", "date"):
        try:
            readings.add(format_value(value, style, language))
        except (ValueError, TypeError):
            break
    return readings


def _listed(names: list[str]) -> str:
    shown = ", ".join(names[:5])
    return shown + (", ..." if len(names) > 5 else "")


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
    return normalize_text(shown) == normalize_text(text)


def normalize_text(text: str) -> str:
    """Text as compared with a reference: no spaces, one kind of minus sign, no case."""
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
        case ValueBlock() if block.label:
            return f"{block.label}: {block.text!r}"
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
