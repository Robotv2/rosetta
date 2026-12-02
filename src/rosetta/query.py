import re
from typing import Any, Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from rosetta.catalog import TableCatalog

FilterOperator = Literal["eq", "ne", "gt", "ge", "lt", "le", "in", "contains"]
AggregateFunction = Literal["sum", "mean", "median", "min", "max", "count", "nunique"]
Scalar = str | int | float | bool

_NUMERIC_FUNCTIONS = {"sum", "mean", "median"}
_SELECTOR = re.compile(r"^@latest(?:-(\d+))?$")


class QueryError(ValueError):
    pass


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    op: FilterOperator
    value: Scalar | list[Scalar] = Field(
        description=(
            "Compared value. A list for 'in'. Dates as ISO strings (YYYY-MM-DD). "
            "Relative selectors pick among the column's distinct values: '@latest', "
            "'@previous', or '@latest-N' for the N-th value before the latest."
        )
    )


class Aggregation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    function: AggregateFunction
    alias: str | None = Field(
        default=None, description="Output column name. Defaults to '<column>_<function>'."
    )

    @property
    def output_name(self) -> str:
        return self.alias or f"{self.column}_{self.function}"


class TableQuery(BaseModel):
    """Read-only query over one table: filter, then aggregate or select, then sort and limit.

    Instead of a table, a query can read the result of another query given as its source,
    to filter or aggregate figures that are already grouped (customers with 2 orders or more).
    """

    model_config = ConfigDict(extra="forbid")

    table: str | None = Field(default=None, description="Table name, as returned by list_tables.")
    source: "TableQuery | None" = Field(
        default=None,
        description="A query whose result is read instead of a table; it cannot have a source.",
    )
    filters: list[Filter] = Field(default_factory=list, description="Combined with AND.")
    group_by: list[str] = Field(default_factory=list)
    aggregations: list[Aggregation] = Field(default_factory=list)
    columns: list[str] = Field(
        default_factory=list,
        description="Columns to keep when there is no aggregation. Empty keeps all columns.",
    )
    sort_by: list[str] = Field(
        default_factory=list, description="Columns of the result, including aggregation aliases."
    )
    descending: bool = False
    limit: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _one_input(self) -> Self:
        if (self.table is None) == (self.source is None):
            raise ValueError(
                "Name the table to read in 'table', or give a 'source' query to read its result "
                "instead; not both"
            )
        if self.source is not None and self.source.source is not None:
            raise ValueError("A source query reads a table; queries nest one level only")
        return self

    @property
    def root_table(self) -> str:
        """The table this query reads in the end, through its source if it has one."""
        return self.source.root_table if self.source is not None else str(self.table)

    @property
    def label(self) -> str:
        return f"'{self.table}'" if self.table is not None else "the source result"


def run_query(catalog: TableCatalog, query: TableQuery) -> pd.DataFrame:
    if query.source is not None:
        return run_on(run_query(catalog, query.source), query)
    return run_on(catalog.get(str(query.table)).frame, query)


def run_on(frame: pd.DataFrame, query: TableQuery) -> pd.DataFrame:
    """Run the steps of a query on a frame already read from its table or its source."""
    validate_query(frame, query)

    original = frame
    for condition in query.filters:
        frame = frame[_mask(frame[condition.column], condition, original[condition.column])]

    if query.aggregations:
        frame = _aggregate(frame, query)
    elif query.columns:
        frame = frame[query.columns]

    if query.sort_by:
        frame = frame.sort_values(query.sort_by, ascending=not query.descending)
    if query.limit is not None:
        frame = frame.head(query.limit)
    return frame.reset_index(drop=True)


def validate_query(frame: pd.DataFrame, query: TableQuery) -> None:
    referenced = [condition.column for condition in query.filters]
    referenced += query.group_by + query.columns
    referenced += [aggregation.column for aggregation in query.aggregations]
    _require_columns(frame, referenced, query.label)

    if query.group_by and not query.aggregations:
        raise QueryError("group_by needs at least one aggregation")
    if query.columns and query.aggregations:
        raise QueryError("Use either columns or aggregations, not both")

    for condition in query.filters:
        _validate_filter(frame[condition.column], condition)

    output_names = [aggregation.output_name for aggregation in query.aggregations]
    if len(set(output_names)) != len(output_names):
        raise QueryError(f"Aggregation names must be unique, got {output_names}")
    for aggregation in query.aggregations:
        function, column = aggregation.function, aggregation.column
        if function in _NUMERIC_FUNCTIONS and not _is_numeric(frame[column]):
            raise QueryError(f"Cannot compute {function} of non-numeric column '{column}'")

    result_columns = query.group_by + output_names if query.aggregations else None
    _require_columns(frame, query.sort_by, query.label, result_columns)


def result_shape(frame: pd.DataFrame, query: TableQuery) -> pd.DataFrame:
    """An empty frame with the columns and types the query would return, without running it."""
    validate_query(frame, query)
    if not query.aggregations:
        return frame[query.columns].iloc[:0] if query.columns else frame.iloc[:0]
    columns = {column: frame[column].iloc[:0] for column in query.group_by}
    for aggregation in query.aggregations:
        values = frame[aggregation.column]
        if aggregation.function in ("count", "nunique"):
            columns[aggregation.output_name] = pd.Series(dtype="int64")
        elif aggregation.function in _NUMERIC_FUNCTIONS:
            columns[aggregation.output_name] = pd.Series(dtype="float64")
        else:
            columns[aggregation.output_name] = values.iloc[:0]
    return pd.DataFrame(columns)


def _require_columns(
    frame: pd.DataFrame,
    columns: list[str],
    table: str,
    available: list[str] | None = None,
) -> None:
    known = available if available is not None else [str(name) for name in frame.columns]
    missing = [column for column in columns if column not in known]
    if missing:
        raise QueryError(
            f"Unknown column(s) {missing} in {table}. Available columns: {', '.join(known)}"
        )


def _validate_filter(values: pd.Series, condition: Filter) -> None:
    if condition.op == "in":
        if not isinstance(condition.value, list):
            raise QueryError(f"Filter 'in' on '{condition.column}' needs a list of values")
        for option in condition.value:
            _selector_offset(option)
        return
    if isinstance(condition.value, list):
        raise QueryError(f"Filter '{condition.op}' on '{condition.column}' needs a single value")
    if condition.op == "contains" or _selector_offset(condition.value) is not None:
        return
    if _is_numeric(values) and not isinstance(condition.value, int | float):
        raise QueryError(f"Column '{condition.column}' is numeric, got {condition.value!r}")
    if pd.api.types.is_datetime64_any_dtype(values):
        _to_timestamp(condition.value, condition.column)


def _selector_offset(value: Scalar) -> int | None:
    if not isinstance(value, str) or not value.startswith("@"):
        return None
    if value == "@previous":
        return 1
    match = _SELECTOR.match(value)
    if match is None:
        raise QueryError(f"Unknown selector {value!r}; use @latest, @previous or @latest-N")
    return int(match.group(1) or 0)


def _resolve(value: Scalar, reference: pd.Series, column: str, is_date: bool) -> Any:
    offset = _selector_offset(value)
    if offset is None:
        return _to_timestamp(value, column) if is_date else value
    distinct = sorted(reference.dropna().unique())
    if offset >= len(distinct):
        raise QueryError(
            f"Column '{column}' has {len(distinct)} distinct values, cannot resolve {value!r}"
        )
    return distinct[-1 - offset]


def _mask(values: pd.Series, condition: Filter, reference: pd.Series) -> pd.Series:
    if condition.op == "contains":
        needle = str(condition.value)
        return values.astype(str).str.contains(needle, case=False, regex=False)

    is_date = pd.api.types.is_datetime64_any_dtype(values)
    if condition.op == "in":
        assert isinstance(condition.value, list)
        options = [_resolve(v, reference, condition.column, is_date) for v in condition.value]
        return values.isin(options)

    assert not isinstance(condition.value, list)
    value = _resolve(condition.value, reference, condition.column, is_date)
    mask: pd.Series
    match condition.op:
        case "eq":
            mask = values == value
        case "ne":
            mask = values != value
        case "gt":
            mask = values > value
        case "ge":
            mask = values >= value
        case "lt":
            mask = values < value
        case "le":
            mask = values <= value
        case _:
            raise QueryError(f"Unsupported operator '{condition.op}'")
    return mask


def _aggregate(frame: pd.DataFrame, query: TableQuery) -> pd.DataFrame:
    if query.group_by:
        named = {
            aggregation.output_name: (aggregation.column, aggregation.function)
            for aggregation in query.aggregations
        }
        return frame.groupby(query.group_by, dropna=False).agg(**named).reset_index()
    row = {
        aggregation.output_name: frame[aggregation.column].agg(aggregation.function)
        for aggregation in query.aggregations
    }
    return pd.DataFrame([row])


def _is_numeric(values: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)


def _to_timestamp(value: Scalar, column: str) -> pd.Timestamp:
    try:
        return pd.Timestamp(str(value))
    except ValueError as error:
        raise QueryError(f"Column '{column}' holds dates, got {value!r}") from error
