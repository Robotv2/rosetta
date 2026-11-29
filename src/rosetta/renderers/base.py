from pathlib import Path
from typing import Protocol

from rosetta.output import OutputDocument


class RenderError(ValueError):
    pass


class Renderer(Protocol):
    suffix: str

    def render(self, document: OutputDocument, path: Path, template: Path | None = None) -> None:
        """Write the document to path, filling the template when one is given."""
