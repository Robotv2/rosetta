from pathlib import Path

import pytest

from rosetta.outlines import OutlineError, read_outline
from rosetta.output import (
    ChartBlock,
    ImageBlock,
    OutputDocument,
    TableBlock,
    TextBlock,
    ValueBlock,
)
from rosetta.renderers import render


def test_rendered_markdown_is_read_back_block_by_block(
    tmp_path: Path, sample_document: OutputDocument, chart_png: Path
) -> None:
    path = tmp_path / "review.md"
    render(sample_document, "markdown", path)

    document = read_outline(path)

    assert document.title == "Sales review"
    [page] = document.pages
    assert page.title == "November 2026"
    assert page.blocks[:5] == [
        ValueBlock(slot="revenue", text="€8.4K", label="Revenue"),
        ValueBlock(slot="vs_october", text="-50.9%", label="vs October"),
        TextBlock(slot="text", text="Revenue halved.\nNorth still leads."),
        TableBlock(
            slot="table",
            columns=["region", "revenue"],
            rows=[["North", "€4.8K"], ["South", "€3.6K"], ["East", "€1.2K"], ["West", "€0.4K"]],
        ),
        ChartBlock(
            slot="chart",
            chart="line",
            categories=["Sep 2026", "Oct 2026", "Nov 2026"],
            series={"revenue": [14405.0, 17106.0, 8401.5]},
        ),
    ]
    image = page.blocks[5]
    assert isinstance(image, ImageBlock)
    assert (image.slot, image.name, image.mime_type) == ("visual", "chart.png", "image/png")
    assert image.data == chart_png.read_bytes()


def test_hand_written_markdown(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text(
        "Intro before any heading.\n"
        "## Highlights\n"
        "- Orders are up\n"
        "* **Top region**: North\n"
        "\n"
        "| product | note |\n"
        "|:---|---:|\n"
        "| A \\| B | fine |\n"
        "\n"
        "| month | units |\n"
        "| --- | --- |\n"
        "| Nov | many |\n"
        "\n"
        "*Bar chart data*\n",
        encoding="utf-8",
    )

    document = read_outline(path)

    assert document.title == "notes"
    assert [page.title for page in document.pages] == ["", "Highlights"]
    assert document.pages[0].blocks == [TextBlock(slot="text", text="Intro before any heading.")]
    assert document.pages[1].blocks == [
        TextBlock(slot="text_2", text="Orders are up"),
        ValueBlock(slot="top_region", text="North", label="Top region"),
        TableBlock(slot="table", columns=["product", "note"], rows=[["A | B", "fine"]]),
        TableBlock(slot="table_2", columns=["month", "units"], rows=[["Nov", "many"]]),
        TextBlock(slot="text_3", text="*Bar chart data*"),
    ]


def test_missing_image_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "report.md"
    path.write_text("![logo](assets/logo.png)\n", encoding="utf-8")

    with pytest.raises(OutlineError, match=r"Image 'logo' points to .*logo\.png, which does not"):
        read_outline(path)
