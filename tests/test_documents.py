from pathlib import Path

import pytest

from rosetta.documents import read_document
from rosetta.readers import UnsupportedFormatError


def test_pdf_has_one_page_per_pdf_page(report_pdf: Path) -> None:
    document = read_document(report_pdf)

    assert document.name == "report"
    assert document.format == "pdf"
    assert document.pages == ["Quarterly results are up", "", "Outlook remains stable"]
    assert document.text == "Quarterly results are up\n\nOutlook remains stable"


def test_docx_keeps_paragraphs_and_tables_in_order(memo_docx: Path) -> None:
    document = read_document(memo_docx)

    assert document.format == "docx"
    assert document.pages == [
        "Board memo\n"
        "Revenue grew in every region.\n"
        "Region | Growth\n"
        "North | 12%\n"
        "Next review in January."
    ]


def test_pptx_has_one_page_per_slide_with_notes(review_pptx: Path) -> None:
    document = read_document(review_pptx)

    assert document.format == "pptx"
    assert document.pages == [
        "Business review\nNotes: Open with the headline figure.",
        "Revenue by region\nRegion | Revenue\nNorth | 120k",
    ]


@pytest.mark.parametrize(("suffix", "expected_format"), [(".md", "md"), (".txt", "txt")])
def test_plain_text_documents(tmp_path: Path, suffix: str, expected_format: str) -> None:
    path = tmp_path / f"notes{suffix}"
    path.write_text("# Notes\n\nCoûts maîtrisés.\n", encoding="cp1252")

    document = read_document(path)

    assert document.format == expected_format
    assert document.pages == ["# Notes\n\nCoûts maîtrisés."]


def test_unknown_document_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "legacy.doc"
    path.write_bytes(b"\xd0\xcf")

    with pytest.raises(UnsupportedFormatError, match=r"\.doc"):
        read_document(path)
