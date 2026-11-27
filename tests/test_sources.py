import shutil
from pathlib import Path

import pytest

from rosetta.readers import UnreadableFileError, UnsupportedFormatError
from rosetta.sources import kind_of, load_inputs


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("sales.csv", "table"),
        ("Budget.XLSX", "table"),
        ("report.pdf", "document"),
        ("deck.pptx", "document"),
        ("notes.md", "document"),
        ("chart.jpeg", "image"),
    ],
)
def test_kind_of(name: str, kind: str) -> None:
    assert kind_of(Path(name)) == kind


def test_unsupported_type_lists_supported_ones() -> None:
    with pytest.raises(UnsupportedFormatError, match=r"'\.zip'.*Supported types: \.csv"):
        kind_of(Path("archive.zip"))


def test_mixed_files_are_sorted_by_kind(
    monthly_workbook: Path, report_pdf: Path, memo_docx: Path, chart_png: Path
) -> None:
    inputs = load_inputs([monthly_workbook, report_pdf, chart_png, memo_docx])

    assert [table.name for table in inputs.tables] == ["monthly/Revenue", "monthly/Headcount"]
    assert [document.name for document in inputs.documents] == ["report", "memo"]
    assert [image.name for image in inputs.images] == ["chart"]
    assert len(inputs) == 5


def test_directory_contributes_its_supported_files(
    tmp_path: Path, sales_csv: Path, chart_png: Path
) -> None:
    folder = tmp_path / "inputs"
    folder.mkdir()
    shutil.copy(sales_csv, folder)
    shutil.copy(chart_png, folder)
    (folder / "readme.html").write_text("<p>ignored</p>")
    (folder / "nested").mkdir()

    inputs = load_inputs([folder])

    assert [table.name for table in inputs.tables] == ["sales"]
    assert [image.name for image in inputs.images] == ["chart"]


def test_explicit_unsupported_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text("<p>hello</p>")

    with pytest.raises(UnsupportedFormatError):
        load_inputs([path])


@pytest.mark.parametrize("name", ["broken.pdf", "broken.docx", "broken.pptx", "broken.xlsx"])
def test_corrupted_files_are_reported_as_unreadable(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"garbage")

    with pytest.raises(UnreadableFileError, match=rf"{name} could not be read"):
        load_inputs([path])


def test_empty_csv_is_reported_as_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")

    with pytest.raises(UnreadableFileError, match=r"empty.csv could not be read as a table"):
        load_inputs([path])
