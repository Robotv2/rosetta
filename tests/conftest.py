from pathlib import Path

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
