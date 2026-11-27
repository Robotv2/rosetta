from pathlib import Path

import pandas as pd
import pytest

from rosetta.readers import UnsupportedFormatError, read_tables


def test_csv_is_read_as_a_single_table(sales_csv: Path) -> None:
    [table] = read_tables(sales_csv)

    assert table.name == "sales"
    assert table.sheet is None
    assert list(table.frame.columns) == ["region", "product", "units", "revenue"]
    assert len(table.frame) == 4
    assert table.frame["revenue"].sum() == pytest.approx(47550.75)


def test_semicolon_export_uses_comma_decimals_and_cp1252(french_export_csv: Path) -> None:
    [table] = read_tables(french_export_csv)

    assert list(table.frame.columns) == ["Région", "Catégorie", "Quantité", "Chiffre d'affaires"]
    assert table.frame["Région"].tolist() == ["Île-de-France", "Bretagne"]
    assert table.frame["Chiffre d'affaires"].tolist() == [14400.50, 8400.25]


def test_tab_separated_file_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "stock.csv"
    path.write_text("sku\tqty\nA1\t3\nB2\t5\n", encoding="utf-8")

    [table] = read_tables(path)

    assert table.frame["qty"].sum() == 8


def test_workbook_yields_one_table_per_non_empty_sheet(monthly_workbook: Path) -> None:
    tables = read_tables(monthly_workbook)

    assert [table.name for table in tables] == ["monthly/Revenue", "monthly/Headcount"]
    assert [table.sheet for table in tables] == ["Revenue", "Headcount"]


def test_workbook_sheet_keeps_column_types(monthly_workbook: Path) -> None:
    revenue = read_tables(monthly_workbook)[0].frame

    assert list(revenue.columns) == ["month", "region", "revenue"]
    assert pd.api.types.is_datetime64_any_dtype(revenue["month"])
    assert revenue["revenue"].sum() == pytest.approx(353_750.0)


def test_title_lines_above_the_header_are_skipped(comex_workbook: Path) -> None:
    [table] = read_tables(comex_workbook)

    assert list(table.frame.columns) == ["Region", "Revenue", "Revenue_1", "col_4"]
    assert table.frame["Region"].tolist() == ["North", "South"]
    assert table.frame["Revenue"].sum() == pytest.approx(218_250.0)
    assert pd.api.types.is_integer_dtype(table.frame["col_4"])


def test_sheet_without_header_gets_generated_column_names(tmp_path: Path) -> None:
    path = tmp_path / "raw.xlsx"
    pd.DataFrame([[1, 2.5], [2, 3.5]]).to_excel(path, header=False, index=False)

    [table] = read_tables(path)

    assert list(table.frame.columns) == ["col_1", "col_2"]
    assert len(table.frame) == 2


def test_unknown_extension_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"%PDF")

    with pytest.raises(UnsupportedFormatError, match=r"\.pdf"):
        read_tables(path)
