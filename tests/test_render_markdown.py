from pathlib import Path

import pytest

from rosetta.output import OutputDocument, Page, TableBlock
from rosetta.renderers import RenderError, render


def test_markdown_rendering(
    tmp_path: Path, sample_document: OutputDocument, chart_png: Path
) -> None:
    path = tmp_path / "review.md"

    render(sample_document, "markdown", path)

    assert path.read_text(encoding="utf-8") == (
        "# Sales review\n"
        "\n"
        "## November 2026\n"
        "\n"
        "- **Revenue**: €8.4K\n"
        "- **vs October**: -50.9%\n"
        "\n"
        "Revenue halved.\nNorth still leads.\n"
        "\n"
        "| region | revenue |\n"
        "| --- | --- |\n"
        "| North | €4.8K |\n"
        "| South | €3.6K |\n"
        "| East | €1.2K |\n"
        "| West | €0.4K |\n"
        "\n"
        "|  | revenue |\n"
        "| --- | --- |\n"
        "| Sep 2026 | 14405 |\n"
        "| Oct 2026 | 17106 |\n"
        "| Nov 2026 | 8401.5 |\n"
        "\n"
        "*Line chart data*\n"
        "\n"
        "![chart.png](review_assets/visual.png)\n"
    )
    assert (tmp_path / "review_assets" / "visual.png").read_bytes() == chart_png.read_bytes()


def test_pipes_in_cells_are_escaped(tmp_path: Path) -> None:
    document = OutputDocument(
        "Pipes", "en", [Page("", [TableBlock(slot="t", columns=["a|b"], rows=[["x|y"]])])]
    )
    path = tmp_path / "pipes.md"

    render(document, "markdown", path)

    assert r"| a\|b |" in path.read_text(encoding="utf-8")


def test_markdown_does_not_take_a_template(tmp_path: Path, sample_document: OutputDocument) -> None:
    with pytest.raises(RenderError, match="Markdown output does not use a template"):
        render(sample_document, "markdown", tmp_path / "out.md", template=tmp_path / "t.md")


def test_unknown_format_lists_available_ones(
    tmp_path: Path, sample_document: OutputDocument
) -> None:
    with pytest.raises(
        RenderError, match=r"Unknown output format 'odt'\. Available formats: markdown"
    ):
        render(sample_document, "odt", tmp_path / "out.odt")


def test_page_title_repeating_the_document_title_is_skipped(tmp_path: Path) -> None:
    document = OutputDocument(
        "Review", "en", [Page("Review", [TableBlock(slot="t", columns=["a"], rows=[["1"]])])]
    )
    path = tmp_path / "review.md"

    render(document, "markdown", path)

    assert path.read_text(encoding="utf-8").startswith("# Review\n\n| a |")
