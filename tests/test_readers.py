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


def test_unknown_extension_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"%PDF")

    with pytest.raises(UnsupportedFormatError, match=r"\.pdf"):
        read_tables(path)
