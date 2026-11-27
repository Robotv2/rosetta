from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile

import docx
import pptx
from docx.opc.exceptions import OpcError
from docx.table import Table as DocxTable
from pptx.exc import PythonPptxError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from rosetta.readers import UnreadableFileError, UnsupportedFormatError, decode_text

_PARSER_ERRORS = (PyPdfError, OpcError, PythonPptxError, BadZipFile, KeyError)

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
    try:
        pages = _read_pages(path, document_format)
    except _PARSER_ERRORS as error:
        raise UnreadableFileError(
            f"{path.name} could not be read as {document_format}: {error}"
        ) from error
    return Document(name=path.stem, source=path, format=document_format, pages=pages)


def _read_pages(path: Path, document_format: DocumentFormat) -> list[str]:
    match document_format:
        case "pdf":
            return _pdf_pages(path)
        case "docx":
            return [_docx_text(path)]
        case "pptx":
            return _pptx_pages(path)
        case "md" | "txt":
            text = decode_text(path.read_bytes())
            return [text.replace("\r\n", "\n").strip()]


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
