import re
from pathlib import Path
from typing import Protocol

from rosetta.output import OutputDocument


class OutlineError(ValueError):
    pass


class OutlineReader(Protocol):
    suffix: str

    def read(self, path: Path) -> OutputDocument:
        """Read a finished document back into blocks, each with the target it was found at."""


class SlotIds:
    """Turn location names like 'KPI 1' into unique identifiers usable as slot ids."""

    def __init__(self) -> None:
        self._taken: set[str] = set()

    def new(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "block"
        if not base[0].isalpha():
            base = f"block_{base}"
        candidate, number = base, 2
        while candidate in self._taken:
            candidate, number = f"{base}_{number}", number + 1
        self._taken.add(candidate)
        return candidate
