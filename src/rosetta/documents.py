from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import docx
import pptx
from docx.table import Table as DocxTable
from pypdf import PdfReader

from rosetta.readers import UnsupportedFormatError, decode_text

DocumentFormat = Literal["pdf", "docx", "pptx", "md", "txt"]

DOCUMENT_FORMATS: dict[str, DocumentFormat] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".pptx": "pptx",
    ".md": "md",
    ".markdown": "md",
    ".txt": "txt",
}


@dataclass(frozen=True)
class Document:
    name: str
    source: Path
    format: DocumentFormat
    pages: list[str]

    @property
    def text(self) -> str:
        return "\n\n".join(page for page in self.pages if page)


def read_document(path: Path) -> Document:
    document_format = DOCUMENT_FORMATS.get(path.suffix.lower())
    if document_format is None:
        raise UnsupportedFormatError(f"Unsupported document type '{path.suffix}' for {path.name}")
    match document_format:
        case "pdf":
            pages = _pdf_pages(path)
        case "docx":
            pages = [_docx_text(path)]
        case "pptx":
            pages = _pptx_pages(path)
        case "md" | "txt":
            text = decode_text(path.read_bytes())
            pages = [text.replace("\r\n", "\n").strip()]
    return Document(name=path.stem, source=path, format=document_format, pages=pages)


def _pdf_pages(path: Path) -> list[str]:
    return [(page.extract_text() or "").strip() for page in PdfReader(path).pages]


def _docx_text(path: Path) -> str:
    blocks: list[str] = []
    for block in docx.Document(str(path)).iter_inner_content():
        if isinstance(block, DocxTable):
            blocks.extend(" | ".join(cell.text.strip() for cell in row.cells) for row in block.rows)
        elif block.text.strip():
            blocks.append(block.text.strip())
    return "\n".join(blocks)


def _pptx_pages(path: Path) -> list[str]:
    pages: list[str] = []
    for slide in pptx.Presentation(str(path)).slides:
        lines: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                lines.append(shape.text_frame.text.strip())
            if shape.has_table:
                lines.extend(
                    " | ".join(cell.text.strip() for cell in row.cells) for row in shape.table.rows
                )
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"Notes: {notes}")
        pages.append("\n".join(lines))
    return pages
