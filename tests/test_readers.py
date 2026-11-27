from pathlib import Path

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


def test_unknown_extension_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"%PDF")

    with pytest.raises(UnsupportedFormatError, match=r"\.pdf"):
        read_tables(path)
