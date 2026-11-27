from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from rosetta.documents import DOCUMENT_FORMATS, Document, read_document
from rosetta.images import IMAGE_SUFFIXES, Image, read_image
from rosetta.readers import TABLE_SUFFIXES, Table, UnsupportedFormatError, read_tables

InputKind = Literal["table", "document", "image"]

SUPPORTED_SUFFIXES = sorted(TABLE_SUFFIXES | DOCUMENT_FORMATS.keys() | IMAGE_SUFFIXES)


@dataclass(frozen=True)
class InputSet:
    tables: list[Table] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.tables) + len(self.documents) + len(self.images)


def kind_of(path: Path) -> InputKind:
    suffix = path.suffix.lower()
    if suffix in TABLE_SUFFIXES:
        return "table"
    if suffix in DOCUMENT_FORMATS:
        return "document"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    raise UnsupportedFormatError(
        f"Unsupported file type '{suffix}' for {path.name}. "
        f"Supported types: {', '.join(SUPPORTED_SUFFIXES)}"
    )


def load_inputs(paths: Iterable[Path]) -> InputSet:
    """Load files of any supported kind. Directories contribute the supported files they contain."""
    inputs = InputSet()
    for path in _expand(paths):
        match kind_of(path):
            case "table":
                inputs.tables.extend(read_tables(path))
            case "document":
                inputs.documents.append(read_document(path))
            case "image":
                inputs.images.append(read_image(path))
    return inputs


def _expand(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(
                child
                for child in sorted(path.iterdir())
                if child.is_file() and child.suffix.lower() in SUPPORTED_SUFFIXES
            )
        else:
            files.append(path)
    return files
