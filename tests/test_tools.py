import json
from pathlib import Path

import pandas as pd
import pytest
from langchain_core.tools import BaseTool

from rosetta.catalog import TableCatalog
from rosetta.query import TableQuery
from rosetta.readers import Table, read_tables
from rosetta.tools import build_table_tools


@pytest.fixture
def tools(monthly_workbook: Path) -> dict[str, BaseTool]:
    orders = pd.DataFrame(
        {"order_id": range(1, 131), "status": ["paid", "paid", "refunded"] * 43 + ["paid"]}
    )
    catalog = TableCatalog(
        [*read_tables(monthly_workbook), Table("orders", Path("orders.csv"), None, orders)]
    )
    return {table_tool.name: table_tool for table_tool in build_table_tools(catalog)}


def test_tools_expose_names_and_descriptions(tools: dict[str, BaseTool]) -> None:
    assert list(tools) == [
        "list_tables",
        "describe_table",
        "preview_rows",
        "distinct_values",
        "query_table",
    ]
    assert all(table_tool.description for table_tool in tools.values())
    assert "table" in tools["describe_table"].args
    assert {"filters", "group_by", "aggregations"} <= set(tools["query_table"].args)


def test_list_tables(tools: dict[str, BaseTool]) -> None:
    assert tools["list_tables"].invoke({}) == (
        "monthly/Revenue: 3 rows x 3 columns (monthly.xlsx, sheet Revenue)\n"
        "monthly/Headcount: 2 rows x 2 columns (monthly.xlsx, sheet Headcount)\n"
        "orders: 130 rows x 2 columns (orders.csv)"
    )


def test_describe_table_returns_profile_json(tools: dict[str, BaseTool]) -> None:
    profile = json.loads(tools["describe_table"].invoke({"table": "monthly/Revenue"}))

    assert profile["rows"] == 3
    assert [column["dtype"] for column in profile["columns"]] == ["date", "string", "integer"]
    assert len(profile["sample"]) == 3


def test_preview_rows_reports_hidden_rows(tools: dict[str, BaseTool]) -> None:
    output = tools["preview_rows"].invoke({"table": "orders", "offset": 10, "limit": 2})

    assert output == "order_id,status\n11,paid\n12,refunded\n... 118 more rows"


def test_preview_rows_is_capped(tools: dict[str, BaseTool]) -> None:
    output = tools["preview_rows"].invoke({"table": "orders", "limit": 500})

    assert output.count("\n") == 51
    assert output.endswith("... 80 more rows")


def test_distinct_values(tools: dict[str, BaseTool]) -> None:
    output = tools["distinct_values"].invoke({"table": "orders", "column": "status"})

    assert output == "status,count\npaid,87\nrefunded,43"


def test_query_table(tools: dict[str, BaseTool]) -> None:
    output = tools["query_table"].invoke(
        {
            "table": "monthly/Revenue",
            "filters": [{"column": "month", "op": "ge", "value": "2026-10-01"}],
            "group_by": ["region"],
            "aggregations": [{"column": "revenue", "function": "sum", "alias": "total"}],
        }
    )

    assert output == "region,total\nNorth,135500\nSouth,98250"


def test_query_table_truncates_large_results(tools: dict[str, BaseTool]) -> None:
    output = tools["query_table"].invoke({"table": "orders"})

    assert output.endswith("... 30 more rows")


def test_query_errors_are_returned_to_the_model(tools: dict[str, BaseTool]) -> None:
    output = tools["query_table"].invoke(
        {"table": "orders", "aggregations": [{"column": "status", "function": "sum"}]}
    )

    assert output == "Cannot compute sum of non-numeric column 'status'"


def test_unknown_table_is_returned_to_the_model(tools: dict[str, BaseTool]) -> None:
    output = tools["describe_table"].invoke({"table": "revenue"})

    assert output.startswith("Unknown table 'revenue'. Available tables: monthly/Revenue")


def test_invalid_arguments_are_explained(tools: dict[str, BaseTool]) -> None:
    output = tools["query_table"].invoke(
        {"table": "orders", "filters": [{"column": "status", "op": "like", "value": "p%"}]}
    )

    assert output.startswith("Invalid arguments: filters.0.op:")


def test_query_results_can_carry_a_note() -> None:
    frame = pd.DataFrame({"revenue": [1.0, 2.0]})
    catalog = TableCatalog([Table("sales", Path("sales.csv"), None, frame)])
    seen = []

    def note(query: TableQuery) -> str:
        seen.append(query.table)
        return "Accepted." if query.aggregations else ""

    query_table = build_table_tools(catalog, note)[-1]

    assert query_table.invoke(
        {"table": "sales", "aggregations": [{"column": "revenue", "function": "sum"}]}
    ) == ("revenue_sum\n3.0\nAccepted.")
    assert query_table.invoke({"table": "sales"}) == "revenue\n1.0\n2.0"
    assert seen == ["sales", "sales"]
