from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from rosetta.catalog import TableCatalog, UnknownTableError
from rosetta.query import QueryError, TableQuery, result_shape, run_query, validate_query
from rosetta.readers import Table


@pytest.fixture
def catalog() -> TableCatalog:
    frame = pd.DataFrame(
        {
            "month": pd.to_datetime(
                ["2026-09-01", "2026-09-01", "2026-10-01", "2026-10-01", "2026-11-01"]
            ),
            "region": ["North", "South", "North", "South", "North"],
            "product": ["Laptop", "Phone", "Laptop", "Tablet", "Phone"],
            "units": [10, 4, 12, 6, 8],
            "revenue": [12_000.0, 2_400.0, 14_400.0, 2_700.0, 4_800.0],
        }
    )
    return TableCatalog([Table(name="sales", source=Path("sales.csv"), sheet=None, frame=frame)])


def query(catalog: TableCatalog, **fields: Any) -> pd.DataFrame:
    return run_query(catalog, TableQuery.model_validate({"table": "sales", **fields}))


def test_empty_query_returns_the_whole_table(catalog: TableCatalog) -> None:
    assert len(query(catalog)) == 5


@pytest.mark.parametrize(
    ("condition", "expected_units"),
    [
        ({"column": "region", "op": "eq", "value": "South"}, [4, 6]),
        ({"column": "region", "op": "ne", "value": "North"}, [4, 6]),
        ({"column": "units", "op": "gt", "value": 8}, [10, 12]),
        ({"column": "units", "op": "ge", "value": 8}, [10, 12, 8]),
        ({"column": "revenue", "op": "lt", "value": 2_700}, [4]),
        ({"column": "revenue", "op": "le", "value": 2_700}, [4, 6]),
        ({"column": "product", "op": "in", "value": ["Tablet", "Phone"]}, [4, 6, 8]),
        ({"column": "product", "op": "contains", "value": "lap"}, [10, 12]),
        ({"column": "month", "op": "ge", "value": "2026-10-01"}, [12, 6, 8]),
        ({"column": "month", "op": "in", "value": ["2026-11-01"]}, [8]),
    ],
)
def test_filters(
    catalog: TableCatalog, condition: dict[str, Any], expected_units: list[int]
) -> None:
    result = query(catalog, filters=[condition])

    assert result["units"].tolist() == expected_units


def test_filters_are_combined_with_and(catalog: TableCatalog) -> None:
    result = query(
        catalog,
        filters=[
            {"column": "region", "op": "eq", "value": "North"},
            {"column": "units", "op": "lt", "value": 11},
        ],
    )

    assert result["units"].tolist() == [10, 8]


def test_grouped_aggregations_sorted_and_limited(catalog: TableCatalog) -> None:
    result = query(
        catalog,
        group_by=["region"],
        aggregations=[
            {"column": "revenue", "function": "sum", "alias": "total"},
            {"column": "product", "function": "nunique"},
        ],
        sort_by=["total"],
        descending=True,
        limit=1,
    )

    assert result.to_dict(orient="records") == [
        {"region": "North", "total": 31_200.0, "product_nunique": 2}
    ]


@pytest.mark.parametrize(
    ("function", "expected"),
    [
        ("sum", 40),
        ("mean", 8),
        ("median", 8),
        ("min", 4),
        ("max", 12),
        ("count", 5),
        ("nunique", 5),
    ],
)
def test_aggregation_without_grouping(catalog: TableCatalog, function: str, expected: int) -> None:
    result = query(catalog, aggregations=[{"column": "units", "function": function}])

    assert result.to_dict(orient="records") == [{f"units_{function}": expected}]


def test_latest_month_with_max_on_dates(catalog: TableCatalog) -> None:
    result = query(catalog, aggregations=[{"column": "month", "function": "max"}])

    assert result.loc[0, "month_max"] == pd.Timestamp("2026-11-01")


def test_column_selection(catalog: TableCatalog) -> None:
    result = query(catalog, columns=["product", "units"], sort_by=["units"], limit=2)

    assert result.to_dict(orient="records") == [
        {"product": "Phone", "units": 4},
        {"product": "Tablet", "units": 6},
    ]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"columns": ["price"]}, r"Unknown column\(s\) \['price'\].*Available columns: month"),
        ({"group_by": ["region"]}, "group_by needs at least one aggregation"),
        (
            {"columns": ["region"], "aggregations": [{"column": "units", "function": "sum"}]},
            "either columns or aggregations",
        ),
        (
            {"aggregations": [{"column": "region", "function": "sum"}]},
            "Cannot compute sum of non-numeric column 'region'",
        ),
        (
            {
                "aggregations": [
                    {"column": "units", "function": "sum", "alias": "x"},
                    {"column": "revenue", "function": "sum", "alias": "x"},
                ]
            },
            "Aggregation names must be unique",
        ),
        (
            {"aggregations": [{"column": "units", "function": "sum"}], "sort_by": ["units"]},
            r"Unknown column\(s\) \['units'\]",
        ),
        ({"filters": [{"column": "units", "op": "gt", "value": "ten"}]}, "is numeric"),
        ({"filters": [{"column": "region", "op": "in", "value": "North"}]}, "needs a list"),
        ({"filters": [{"column": "region", "op": "eq", "value": ["North"]}]}, "single value"),
        ({"filters": [{"column": "month", "op": "gt", "value": "soon"}]}, "holds dates"),
    ],
)
def test_invalid_queries_explain_the_problem(
    catalog: TableCatalog, fields: dict[str, Any], message: str
) -> None:
    with pytest.raises(QueryError, match=message):
        query(catalog, **fields)


def test_unknown_table(catalog: TableCatalog) -> None:
    with pytest.raises(UnknownTableError):
        run_query(catalog, TableQuery(table="orders"))


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValueError, match="where"):
        TableQuery.model_validate({"table": "sales", "where": "units > 3"})


@pytest.mark.parametrize(
    ("column", "op", "value", "expected_units"),
    [
        ("month", "eq", "@latest", [8]),
        ("month", "eq", "@previous", [12, 6]),
        ("month", "eq", "@latest-2", [10, 4]),
        ("month", "in", ["@latest", "@previous"], [12, 6, 8]),
        ("month", "lt", "@latest", [10, 4, 12, 6]),
        ("units", "ge", "@latest", [12]),
        ("region", "eq", "@latest", [4, 6]),
    ],
)
def test_relative_selectors(
    catalog: TableCatalog, column: str, op: str, value: Any, expected_units: list[int]
) -> None:
    result = query(catalog, filters=[{"column": column, "op": op, "value": value}])

    assert result["units"].tolist() == expected_units


def test_selectors_resolve_on_the_whole_column(catalog: TableCatalog) -> None:
    result = query(
        catalog,
        filters=[
            {"column": "region", "op": "eq", "value": "South"},
            {"column": "month", "op": "eq", "value": "@latest"},
        ],
    )

    assert result.empty


def test_selector_beyond_available_values(catalog: TableCatalog) -> None:
    with pytest.raises(
        QueryError, match="'month' has 3 distinct values, cannot resolve '@latest-3'"
    ):
        query(catalog, filters=[{"column": "month", "op": "eq", "value": "@latest-3"}])


@pytest.mark.parametrize("value", ["@last", "@latest+1", ["@latest", "@first"]])
def test_unknown_selector(catalog: TableCatalog, value: Any) -> None:
    op = "in" if isinstance(value, list) else "eq"

    with pytest.raises(QueryError, match="Unknown selector"):
        query(catalog, filters=[{"column": "month", "op": op, "value": value}])


def test_selectors_pass_validation_without_data() -> None:
    frame = pd.DataFrame(
        {"month": pd.Series(dtype="datetime64[ns]"), "units": pd.Series(dtype="int64")}
    )
    selector_query = TableQuery.model_validate(
        {
            "table": "sales",
            "filters": [
                {"column": "month", "op": "eq", "value": "@previous"},
                {"column": "units", "op": "le", "value": "@latest"},
            ],
        }
    )

    validate_query(frame, selector_query)


BY_REGION = {
    "table": "sales",
    "group_by": ["region"],
    "aggregations": [
        {"column": "revenue", "function": "sum", "alias": "revenue"},
        {"column": "units", "function": "count", "alias": "orders"},
    ],
}


def test_a_query_can_read_the_result_of_another(catalog: TableCatalog) -> None:
    big_regions = TableQuery.model_validate(
        {
            "source": BY_REGION,
            "filters": [{"column": "orders", "op": "ge", "value": 3}],
            "aggregations": [{"column": "revenue", "function": "sum"}],
        }
    )

    assert run_query(catalog, big_regions).iat[0, 0] == 31_200.0
    assert big_regions.root_table == "sales"


def test_relative_selectors_work_inside_a_source(catalog: TableCatalog) -> None:
    latest = {**BY_REGION, "filters": [{"column": "month", "op": "eq", "value": "@previous"}]}
    average = TableQuery.model_validate(
        {"source": latest, "aggregations": [{"column": "revenue", "function": "mean"}]}
    )

    assert run_query(catalog, average).iat[0, 0] == (14_400.0 + 2_700.0) / 2


def test_unknown_columns_of_a_source_are_named(catalog: TableCatalog) -> None:
    wrong = TableQuery.model_validate(
        {"source": BY_REGION, "aggregations": [{"column": "units", "function": "sum"}]}
    )

    with pytest.raises(QueryError, match=r"Unknown column\(s\) \['units'\] in the source result"):
        run_query(catalog, wrong)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "exactly one of 'table' or 'source'"),
        ({"table": "sales", "source": BY_REGION}, "exactly one of 'table' or 'source'"),
        ({"source": {"source": BY_REGION}}, "nest one level only"),
    ],
)
def test_a_query_reads_one_table_or_one_source(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        TableQuery.model_validate(fields)


def test_the_shape_of_a_result_is_known_without_running_it(catalog: TableCatalog) -> None:
    frame = catalog.get("sales").frame

    shape = result_shape(frame, TableQuery.model_validate(BY_REGION))

    assert shape.empty
    assert {name: str(dtype) for name, dtype in shape.dtypes.items()} == {
        "region": str(frame["region"].dtype),
        "revenue": "float64",
        "orders": "int64",
    }
