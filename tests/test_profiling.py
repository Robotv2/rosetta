from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from rosetta.profiling import format_value, logical_type, profile_column, profile_table
from rosetta.readers import read_tables


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([True, False], "boolean"),
        ([1, 2], "integer"),
        ([1.5, np.nan], "float"),
        (pd.to_datetime(["2026-01-01"]), "date"),
        (["a", "b"], "string"),
        (["a", 1], "string"),
    ],
)
def test_logical_type(values: list[object], expected: str) -> None:
    assert logical_type(pd.Series(values)) == expected


def test_numeric_column_profile_has_statistics() -> None:
    profile = profile_column("revenue", pd.Series([10.0, 20.0, np.nan, 30.0, 30.0]))

    assert profile.dtype == "float"
    assert profile.non_null == 4
    assert profile.unique == 3
    assert profile.examples == ["10.0", "20.0", "30.0"]
    assert (profile.minimum, profile.maximum, profile.mean) == (10.0, 30.0, 22.5)


def test_integer_column_bounds_stay_integers() -> None:
    profile = profile_column("units", pd.Series([3, 12, 7]))

    assert profile.minimum == 3
    assert isinstance(profile.minimum, int)
    assert profile.model_dump_json().count(".0") == 0


def test_date_column_profile_has_iso_bounds() -> None:
    profile = profile_column("month", pd.Series(pd.to_datetime(["2026-10-01", "2026-09-01"])))

    assert profile.dtype == "date"
    assert (profile.minimum, profile.maximum) == ("2026-09-01", "2026-10-01")
    assert profile.mean is None


def test_empty_column_profile() -> None:
    profile = profile_column("comment", pd.Series([np.nan, np.nan], dtype=object))

    assert profile.non_null == 0
    assert profile.examples == []
    assert profile.minimum is None


def test_table_profile_from_workbook(monthly_workbook: Path) -> None:
    profile = profile_table(read_tables(monthly_workbook)[0], sample_rows=2)

    assert profile.name == "monthly/Revenue"
    assert profile.sheet == "Revenue"
    assert profile.rows == 3
    assert [column.dtype for column in profile.columns] == ["date", "string", "integer"]
    assert profile.sample == [
        {"month": "2026-09-01", "region": "North", "revenue": "120000"},
        {"month": "2026-10-01", "region": "North", "revenue": "135500"},
    ]


def test_table_profile_is_json_serializable(sales_csv: Path) -> None:
    profile = profile_table(read_tables(sales_csv)[0])

    assert '"name":"sales"' in profile.model_dump_json()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ""),
        (float("nan"), ""),
        (pd.NaT, ""),
        (pd.Timestamp("2026-11-01"), "2026-11-01"),
        (pd.Timestamp("2026-11-01 14:30"), "2026-11-01T14:30:00"),
        (1 / 3, "0.3333"),
        (42, "42"),
    ],
)
def test_format_value(value: object, expected: str) -> None:
    assert format_value(value) == expected
