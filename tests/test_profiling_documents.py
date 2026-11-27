from pathlib import Path

from rosetta.documents import Document, read_document
from rosetta.images import read_image
from rosetta.profiling import profile_document, profile_image


def test_document_profile(report_pdf: Path) -> None:
    profile = profile_document(read_document(report_pdf))

    assert profile.format == "pdf"
    assert profile.pages == 3
    assert profile.characters == 48
    assert profile.has_text
    assert profile.excerpt == "Quarterly results are up Outlook remains stable"


def test_long_excerpt_is_truncated() -> None:
    document = Document(name="long", source=Path("long.txt"), format="txt", pages=["word " * 200])

    excerpt = profile_document(document).excerpt

    assert len(excerpt) <= 303
    assert excerpt.endswith("word...")


def test_document_without_text() -> None:
    document = Document(name="scan", source=Path("scan.pdf"), format="pdf", pages=["", " "])

    profile = profile_document(document)

    assert not profile.has_text
    assert profile.excerpt == ""


def test_image_profile(chart_png: Path) -> None:
    profile = profile_image(read_image(chart_png))

    assert (profile.mime_type, profile.width, profile.height) == ("image/png", 64, 32)
    assert profile.size_bytes == chart_png.stat().st_size
