from pathlib import Path

from rosetta.output import OutputDocument
from rosetta.renderers.base import Renderer, RenderError
from rosetta.renderers.markdown import MarkdownRenderer
from rosetta.renderers.pptx import PptxRenderer

RENDERERS: dict[str, Renderer] = {
    "markdown": MarkdownRenderer(),
    "pptx": PptxRenderer(),
}

__all__ = ["RENDERERS", "RenderError", "Renderer", "render"]


def render(
    document: OutputDocument, output_format: str, path: Path, template: Path | None = None
) -> None:
    renderer = RENDERERS.get(output_format)
    if renderer is None:
        available = ", ".join(sorted(RENDERERS))
        raise RenderError(
            f"Unknown output format '{output_format}'. Available formats: {available}"
        )
    renderer.render(document, path, template)
