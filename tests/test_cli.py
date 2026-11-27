import json
from pathlib import Path

from typer.testing import CliRunner

from rosetta import __version__
from rosetta.cli import app

runner = CliRunner()


def test_version_prints_package_version() -> None:
    result = runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_no_arguments_shows_help() -> None:
    result = runner.invoke(app, [])

    assert "Usage" in result.output


def test_inspect_lists_tables_and_columns(monthly_workbook: Path, sales_csv: Path) -> None:
    result = runner.invoke(app, ["inspect", str(monthly_workbook), str(sales_csv)])

    assert result.exit_code == 0
    assert "monthly/Revenue  (monthly.xlsx, 3 rows)" in result.stdout
    assert "monthly/Headcount" in result.stdout
    assert "sales  (sales.csv, 4 rows)" in result.stdout
    assert "date     3 values, 3 distinct, 2026-09-01 to 2026-11-01" in result.stdout
    assert "e.g. North, South" in result.stdout


def test_inspect_json_output(sales_csv: Path) -> None:
    result = runner.invoke(app, ["inspect", str(sales_csv), "--json", "--sample", "1"])

    [profile] = json.loads(result.stdout)
    assert profile["name"] == "sales"
    assert profile["rows"] == 4
    assert len(profile["sample"]) == 1


def test_inspect_rejects_unsupported_files(tmp_path: Path) -> None:
    path = tmp_path / "deck.pdf"
    path.write_bytes(b"%PDF")

    result = runner.invoke(app, ["inspect", str(path)])

    assert result.exit_code == 1
    assert "Unsupported file type '.pdf'" in result.stderr
