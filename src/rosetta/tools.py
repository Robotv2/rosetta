from collections.abc import Callable
from functools import wraps
from typing import Any

import pandas as pd
from langchain_core.tools import BaseTool, ToolException, tool
from pydantic import ValidationError

from rosetta.catalog import TableCatalog
from rosetta.profiling import profile_table
from rosetta.query import TableQuery, run_query

MAX_PREVIEW_ROWS = 50
MAX_RESULT_ROWS = 100


def build_table_tools(
    catalog: TableCatalog, after_query: Callable[[TableQuery], str] | None = None
) -> list[BaseTool]:
    """Read-only tools over the catalog; after_query may add a note to every query result."""

    @tool(parse_docstring=True)
    @_report_errors
    def list_tables() -> str:
        """List the available tables with their size and origin."""
        lines = []
        for name in catalog.names():
            table = catalog.get(name)
            rows, columns = table.frame.shape
            origin = table.source.name + (f", sheet {table.sheet}" if table.sheet else "")
            lines.append(f"{name}: {rows} rows x {columns} columns ({origin})")
        return "\n".join(lines) or "No tables loaded."

    @tool(parse_docstring=True)
    @_report_errors
    def describe_table(table: str) -> str:
        """Describe the columns of a table: type, fill rate, distinct values, range and examples.

        Args:
            table: Table name, as returned by list_tables.
        """
        return profile_table(catalog.get(table), sample_rows=3).model_dump_json(exclude_none=True)

    @tool(parse_docstring=True)
    @_report_errors
    def preview_rows(table: str, offset: int = 0, limit: int = 20) -> str:
        """Show raw rows of a table as CSV.

        Args:
            table: Table name, as returned by list_tables.
            offset: Index of the first row to show.
            limit: Number of rows to show, at most 50.
        """
        frame = catalog.get(table).frame
        limit = min(max(limit, 1), MAX_PREVIEW_ROWS)
        offset = max(offset, 0)
        return _to_csv(
            frame.iloc[offset : offset + limit], hidden=max(len(frame) - offset - limit, 0)
        )

    @tool(parse_docstring=True)
    @_report_errors
    def distinct_values(table: str, column: str, limit: int = 30) -> str:
        """Count the occurrences of each value of a column, most frequent first.

        Args:
            table: Table name, as returned by list_tables.
            column: Column name.
            limit: Number of values to show.
        """
        frame = catalog.get(table).frame
        if column not in frame.columns:
            raise ValueError(f"Unknown column '{column}'. Available columns: {list(frame.columns)}")
        counts = frame[column].value_counts(dropna=False).rename("count").reset_index()
        limit = max(limit, 1)
        return _to_csv(counts.head(limit), hidden=max(len(counts) - limit, 0))

    @tool(args_schema=TableQuery)
    @_report_errors
    def query_table(**fields: Any) -> str:
        """Filter, group and aggregate a table. Prefer this over reading rows to compute figures."""
        query = TableQuery.model_validate(fields)
        result = run_query(catalog, query)
        text = _to_csv(result.head(MAX_RESULT_ROWS), hidden=max(len(result) - MAX_RESULT_ROWS, 0))
        note = after_query(query) if after_query is not None else ""
        return f"{text}\n{note}" if note else text

    tools: list[BaseTool] = [
        list_tables,
        describe_table,
        preview_rows,
        distinct_values,
        query_table,
    ]
    for table_tool in tools:
        table_tool.handle_tool_error = True
        table_tool.handle_validation_error = explain_validation_error
    return tools


def _report_errors(function: Callable[..., str]) -> Callable[..., str]:
    # LangChain only hands ToolException messages back to the model; anything else aborts the run.
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return function(*args, **kwargs)
        except ValueError as error:
            raise ToolException(str(error)) from error

    return wrapper


def explain_validation_error(error: Exception) -> str:
    if not isinstance(error, ValidationError):
        return f"Invalid arguments: {error}"
    problems = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        problems.append(f"{location}: {message}" if location else message)
    return "Invalid arguments: " + "; ".join(problems)


def _to_csv(frame: pd.DataFrame, hidden: int) -> str:
    if frame.empty:
        return "No rows."
    text = frame.to_csv(index=False, lineterminator="\n").rstrip("\n")
    if hidden:
        text += f"\n... {hidden} more rows"
    return text
