from pathlib import Path

import pandas as pd
import pytest

from rosetta.catalog import TableCatalog, UnknownTableError
from rosetta.readers import Table


def test_catalog_indexes_tables_from_every_file(monthly_workbook: Path, sales_csv: Path) -> None:
    catalog = TableCatalog.from_paths([monthly_workbook, sales_csv])

    assert catalog.names() == ["monthly/Revenue", "monthly/Headcount", "sales"]
    assert len(catalog) == 3
    assert "sales" in catalog
    assert catalog.get("monthly/Headcount").sheet == "Headcount"


def test_unknown_table_error_lists_available_names(sales_csv: Path) -> None:
    catalog = TableCatalog.from_paths([sales_csv])

    with pytest.raises(UnknownTableError, match="Available tables: sales"):
        catalog.get("sale")


def test_duplicate_table_names_are_rejected() -> None:
    table = Table(name="sales", source=Path("sales.csv"), sheet=None, frame=pd.DataFrame())

    with pytest.raises(ValueError, match="Two tables are named 'sales'"):
        TableCatalog([table, table])


def test_catalog_profiles(sales_csv: Path) -> None:
    [profile] = TableCatalog.from_paths([sales_csv]).profiles(sample_rows=1)

    assert profile.name == "sales"
    assert len(profile.sample) == 1
