from pathlib import Path

from rosetta.outlines.base import OutlineError, OutlineReader
from rosetta.outlines.pptx import PptxOutlineReader
from rosetta.output import OutputDocument

READERS: dict[str, OutlineReader] = {reader.suffix: reader for reader in [PptxOutlineReader()]}

__all__ = ["READERS", "OutlineError", "OutlineReader", "read_outline"]


def read_outline(path: Path) -> OutputDocument:
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        available = ", ".join(sorted(READERS))
        raise OutlineError(
            f"Cannot read the structure of {path.name}. Supported reference formats: {available}"
        )
    return reader.read(path)
