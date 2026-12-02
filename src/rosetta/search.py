from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import pandas as pd

from rosetta.catalog import TableCatalog
from rosetta.examples import Example
from rosetta.figures import Candidate, ColumnFormats, InlineExpression, Locale, fit, intersect_fits
from rosetta.query import AggregateFunction, Aggregation, Filter, QueryError, TableQuery

FUNCTIONS: tuple[AggregateFunction, ...] = ("sum", "mean", "count", "min", "max")
MAX_GROUPS = 50


@dataclass(frozen=True)
class Found:
    candidate: Candidate
    fits: dict[Locale, ColumnFormats]


def find_obvious(
    examples: Sequence[Example], slots: Sequence[str], locales: Sequence[Locale]
) -> dict[str, Found]:
    """Try simple figures, simplest first, and keep the first one that fits each slot everywhere."""
    found: dict[str, Found] = {}
    for candidate in obvious_candidates(examples[0].bound.tables):
        remaining = [slot for slot in slots if slot not in found]
        if not remaining:
            break
        try:
            results = [candidate.compute(example.bound.tables) for example in examples]
        except (QueryError, ValueError):
            continue
        for slot in remaining:
            fits: dict[Locale, ColumnFormats] | None = None
            for example, result in zip(examples, results, strict=True):
                try:
                    block = example.reference.block(slot)
                except KeyError:
                    fits = {}
                    break
                matched, _ = fit(result, block, locales)
                fits = matched if fits is None else intersect_fits(fits, matched)
                if not fits:
                    break
            if fits:
                found[slot] = Found(candidate, fits)
    return found


def obvious_candidates(tables: TableCatalog) -> Iterator[Candidate]:
    """Totals, then the same per period, then changes between periods, then figures by group."""
    for name in tables.names():
        frame = tables.get(name).frame
        numeric = [column for column in frame.columns if _is_numeric(frame[column])]
        periods = [column for column in frame.columns if _is_period(frame[column])]
        groups = [
            column
            for column in frame.columns
            if column not in periods
            and not _is_numeric(frame[column])
            and 1 < frame[column].nunique() <= MAX_GROUPS
        ]
        filters: list[list[Filter]] = [[]]
        filters += [[Filter(column=p, op="eq", value=s)] for p in periods for s in _SELECTORS]

        for chosen in filters:
            for column in numeric:
                for function in FUNCTIONS:
                    yield Candidate(query=_query(name, chosen, column, function))

        for period in periods:
            latest, previous = ([Filter(column=period, op="eq", value=s)] for s in _SELECTORS)
            for column in numeric:
                for function in FUNCTIONS:
                    figures = {
                        "latest": _query(name, latest, column, function),
                        "previous": _query(name, previous, column, function),
                    }
                    for expression in ("(latest - previous) / previous", "latest - previous"):
                        yield Candidate(
                            formula=InlineExpression(expression=expression, figures=figures)
                        )

        for group in [*groups, *periods]:
            for chosen in filters:
                if any(condition.column == group for condition in chosen):
                    continue
                for column in numeric:
                    for function in FUNCTIONS:
                        query = _query(name, chosen, column, function, group)
                        yield Candidate(query=query)
                        for descending in (True, False):
                            sorted_query = query.model_copy(
                                update={"sort_by": [column], "descending": descending}
                            )
                            yield Candidate(query=sorted_query)


_SELECTORS = ("@latest", "@previous")


def _query(
    table: str, filters: list[Filter], column: str, function: AggregateFunction, group: str = ""
) -> TableQuery:
    return TableQuery(
        table=table,
        filters=filters,
        group_by=[group] if group else [],
        aggregations=[
            Aggregation(column=column, function=function, alias=column if group else None)
        ],
    )


def _is_numeric(values: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)


def _is_period(values: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(values):
        return True
    if not pd.api.types.is_string_dtype(values) or values.dropna().empty:
        return False
    try:
        pd.to_datetime(values.dropna(), format="ISO8601")
    except (ValueError, TypeError):
        return False
    return True
