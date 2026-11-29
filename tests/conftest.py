import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import docx
import pandas as pd
import pptx
import pytest
from PIL import Image as PILImage
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

from rosetta.output import (
    ChartBlock,
    ImageBlock,
    OutputDocument,
    Page,
    TableBlock,
    TextBlock,
    ValueBlock,
)


@pytest.fixture
def chart_png(tmp_path: Path) -> Path:
    path = tmp_path / "chart.png"
    PILImage.new("RGB", (64, 32), color=(30, 90, 160)).save(path)
    return path


def build_pdf(pages: list[str]) -> bytes:
    page_ids = [4 + 2 * index for index in range(len(pages))]
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for page_id, text in zip(page_ids, pages, strict=True):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {page_id + 1} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")

    output = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    output += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return output


@pytest.fixture
def make_pdf(tmp_path: Path) -> Callable[[str, list[str]], Path]:
    def make(name: str, pages: list[str]) -> Path:
        path = tmp_path / name
        path.write_bytes(build_pdf(pages))
        return path

    return make


@pytest.fixture
def report_pdf(make_pdf: Callable[[str, list[str]], Path]) -> Path:
    return make_pdf("report.pdf", ["Quarterly results are up", "", "Outlook remains stable"])


@pytest.fixture
def memo_docx(tmp_path: Path) -> Path:
    path = tmp_path / "memo.docx"
    document = docx.Document()
    document.add_heading("Board memo", level=1)
    document.add_paragraph("Revenue grew in every region.")
    table = document.add_table(rows=2, cols=2)
    for row, values in zip(table.rows, [("Region", "Growth"), ("North", "12%")], strict=True):
        for cell, value in zip(row.cells, values, strict=True):
            cell.text = value
    document.add_paragraph("Next review in January.")
    document.save(str(path))
    return path


@pytest.fixture
def review_pptx(tmp_path: Path) -> Path:
    path = tmp_path / "review.pptx"
    presentation = pptx.Presentation()
    title_slide = presentation.slides.add_slide(presentation.slide_layouts[0])
    assert title_slide.shapes.title is not None
    title_slide.shapes.title.text = "Business review"
    title_slide.notes_slide.notes_text_frame.text = "Open with the headline figure."
    table_slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    assert table_slide.shapes.title is not None
    table_slide.shapes.title.text = "Revenue by region"
    table = table_slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    for row_index, values in enumerate([("Region", "Revenue"), ("North", "120k")]):
        for column_index, value in enumerate(values):
            table.cell(row_index, column_index).text = value
    presentation.save(str(path))
    return path


@pytest.fixture
def sales_csv(tmp_path: Path) -> Path:
    path = tmp_path / "sales.csv"
    path.write_text(
        "region,product,units,revenue\n"
        "North,Laptop,12,14400.50\n"
        "North,Phone,30,18000.00\n"
        "South,Laptop,7,8400.25\n"
        "South,Tablet,15,6750.00\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def french_export_csv(tmp_path: Path) -> Path:
    path = tmp_path / "export_ventes.csv"
    path.write_text(
        "Région;Catégorie;Quantité;Chiffre d'affaires\n"
        "Île-de-France;Électronique;12;14400,50\n"
        "Bretagne;Électroménager;7;8400,25\n",
        encoding="cp1252",
    )
    return path


@pytest.fixture
def monthly_workbook(tmp_path: Path) -> Path:
    path = tmp_path / "monthly.xlsx"
    revenue = pd.DataFrame(
        {
            "month": pd.to_datetime(["2026-09-01", "2026-10-01", "2026-11-01"]),
            "region": ["North", "North", "South"],
            "revenue": [120_000.0, 135_500.0, 98_250.0],
        }
    )
    headcount = pd.DataFrame({"team": ["Sales", "Support"], "fte": [14, 9]})
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        revenue.to_excel(writer, sheet_name="Revenue", index=False)
        headcount.to_excel(writer, sheet_name="Headcount", index=False)
        pd.DataFrame().to_excel(writer, sheet_name="Notes", index=False)
    return path


@pytest.fixture
def comex_workbook(tmp_path: Path) -> Path:
    path = tmp_path / "comex.xlsx"
    rows = [
        ["Monthly business review", None, None, None],
        ["Generated on 2026-11-02", None, None, None],
        [None, None, None, None],
        ["Region", "Revenue", "Revenue", None],
        ["North", 120_000.0, 118_000.0, 2025],
        ["South", 98_250.0, 101_400.0, 2025],
    ]
    pd.DataFrame(rows).to_excel(
        path, sheet_name="Summary", header=False, index=False, engine="openpyxl"
    )
    return path


@pytest.fixture
def spec_payload() -> dict[str, Any]:
    return {
        "name": "Business review",
        "description": "Revenue commentary with the board memo and chart as context.",
        "inputs": [
            {
                "role": "revenue",
                "kind": "table",
                "file_pattern": "monthly*.xlsx",
                "sheet": "Revenue",
                "columns": [
                    {"name": "month", "dtype": "date"},
                    {"name": "region", "dtype": "string"},
                    {"name": "revenue", "dtype": "float"},
                ],
            },
            {"role": "memo", "kind": "document", "file_pattern": "memo*.docx"},
            {"role": "chart", "kind": "image", "file_pattern": "chart*.png"},
        ],
        "metrics": [
            {
                "name": "revenue_by_region",
                "query": {
                    "table": "revenue",
                    "group_by": ["region"],
                    "aggregations": [{"column": "revenue", "function": "sum", "alias": "total"}],
                    "sort_by": ["total"],
                    "descending": True,
                },
            },
            {
                "name": "latest_month",
                "query": {
                    "table": "revenue",
                    "aggregations": [{"column": "month", "function": "max"}],
                },
            },
        ],
        "output": {
            "language": "en",
            "tone": "factual",
            "pages": [
                {
                    "title": "Overview",
                    "slots": [
                        {
                            "id": "month",
                            "kind": "value",
                            "metric": "latest_month",
                            "label": "Latest month",
                        },
                        {"id": "regions", "kind": "table", "metric": "revenue_by_region"},
                        {"id": "trend", "kind": "chart", "metric": "revenue_by_region"},
                        {"id": "visual", "kind": "image", "input": "chart"},
                        {
                            "id": "summary",
                            "kind": "text",
                            "instructions": "Summarise revenue by region for the latest month.",
                            "metrics": ["revenue_by_region", "latest_month"],
                            "inputs": ["memo", "chart"],
                        },
                    ],
                }
            ],
        },
    }


def text_only_output() -> dict[str, Any]:
    return {"pages": [{"slots": [{"id": "summary", "kind": "text", "instructions": "Comment."}]}]}


@pytest.fixture
def sample_document(chart_png: Path) -> OutputDocument:
    return OutputDocument(
        title="Sales review",
        language="en",
        pages=[
            Page(
                "November 2026",
                [
                    ValueBlock(slot="revenue", text="€8.4K", label="Revenue", target="shape:KPI 1"),
                    ValueBlock(
                        slot="change", text="-50.9%", label="vs October", target="shape:KPI 2"
                    ),
                    TextBlock(
                        slot="comment",
                        text="Revenue halved.\nNorth still leads.",
                        target="shape:Comment",
                    ),
                    TableBlock(
                        slot="regions",
                        target="shape:Regions",
                        columns=["region", "revenue"],
                        rows=[
                            ["North", "€4.8K"],
                            ["South", "€3.6K"],
                            ["East", "€1.2K"],
                            ["West", "€0.4K"],
                        ],
                    ),
                    ChartBlock(
                        slot="trend",
                        target="shape:Trend",
                        chart="line",
                        categories=["Sep 2026", "Oct 2026", "Nov 2026"],
                        series={"revenue": [14405.0, 17106.0, 8401.5]},
                    ),
                    ImageBlock(
                        slot="visual",
                        target="shape:Visual",
                        name="chart.png",
                        mime_type="image/png",
                        data=chart_png.read_bytes(),
                    ),
                ],
            )
        ],
    )


@pytest.fixture
def review_template(tmp_path: Path) -> Path:
    """One-slide deck with named shapes, as an analyst would have built it by hand."""
    presentation = pptx.Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])

    def textbox(name: str, top: float, lines: list[str], size: int, bold: bool) -> None:
        shape = slide.shapes.add_textbox(Inches(0.5), Inches(top), Inches(4), Inches(1))
        shape.name = name
        frame = shape.text_frame
        for index, line in enumerate(lines):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            run = paragraph.add_run()
            run.text = line
            run.font.size, run.font.bold = Pt(size), bold
            run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)

    textbox("KPI 1", 0.3, ["€12.0K"], 28, True)
    textbox("KPI 2", 1.3, ["+3.1%"], 28, True)
    textbox(
        "Comment",
        2.3,
        ["Old comment, first line.", "Old second line.", "Old third line."],
        14,
        False,
    )

    table = slide.shapes.add_table(2, 2, Inches(5), Inches(0.3), Inches(4), Inches(0.8))
    table.name = "Regions"
    for row, values in enumerate([("Region", "Revenue"), ("North", "€9.9K")]):
        for column, value in enumerate(values):
            table.table.cell(row, column).text = value

    data = CategoryChartData()
    data.categories = ["Jun", "Jul"]
    data.add_series("revenue", (1.0, 2.0))
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(2), Inches(4), Inches(3), data
    )
    chart.name = "Trend"

    logo = io.BytesIO()
    PILImage.new("RGB", (100, 100), color=(200, 200, 200)).save(logo, format="PNG")
    picture = slide.shapes.add_picture(logo, Inches(0.5), Inches(4.5), Inches(3), Inches(3))
    picture.name = "Visual"

    path = tmp_path / "review_template.pptx"
    presentation.save(str(path))
    return path
