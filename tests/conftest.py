from pathlib import Path

import pandas as pd
import pytest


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
