from pathlib import Path
from typing import Protocol

from rosetta.output import OutputDocument


class OutlineError(ValueError):
    pass


class OutlineReader(Protocol):
    suffix: str

    def read(self, path: Path) -> OutputDocument:
        """Read a finished document back into blocks, each with the target it was found at."""
