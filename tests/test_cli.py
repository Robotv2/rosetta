import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pptx
import pytest
from fakes import ScriptedChatModel
from typer.testing import CliRunner

from rosetta import __version__, cli
from rosetta.cli import app
from rosetta.llm import ModelError
from rosetta.spec import TransformationSpec, save_spec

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

    payload = json.loads(result.stdout)
    [profile] = payload["tables"]
    assert profile["name"] == "sales"
    assert profile["rows"] == 4
    assert len(profile["sample"]) == 1
    assert payload["documents"] == payload["images"] == []


def test_inspect_describes_documents_and_images(
    report_pdf: Path, review_pptx: Path, chart_png: Path
) -> None:
    result = runner.invoke(app, ["inspect", str(report_pdf), str(review_pptx), str(chart_png)])

    assert result.exit_code == 0
    assert "report  (report.pdf, 3 pages, 48 characters)" in result.stdout
    assert "  Quarterly results are up Outlook remains stable" in result.stdout
    assert "review  (review.pptx, 2 pages," in result.stdout
    assert "chart  (chart.png, image/png, 64x32," in result.stdout


def test_inspect_flags_documents_without_text(
    make_pdf: Callable[[str, list[str]], Path],
) -> None:
    result = runner.invoke(app, ["inspect", str(make_pdf("scan.pdf", ["", ""]))])

    assert "No extractable text, possibly a scan." in result.stdout


def test_inspect_accepts_directories(tmp_path: Path) -> None:
    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert result.stdout.strip() == "No supported files found."


def test_inspect_rejects_unsupported_files(tmp_path: Path) -> None:
    path = tmp_path / "archive.zip"
    path.write_bytes(b"PK")

    result = runner.invoke(app, ["inspect", str(path)])

    assert result.exit_code == 1
    assert "Unsupported file type '.zip'" in result.stderr


def test_inspect_reports_unreadable_files(tmp_path: Path) -> None:
    path = tmp_path / "broken.docx"
    path.write_bytes(b"garbage")

    result = runner.invoke(app, ["inspect", str(path)])

    assert result.exit_code == 1
    assert "Error: broken.docx could not be read as docx" in result.stderr


@pytest.fixture
def spec_file(tmp_path: Path, spec_payload: dict[str, Any]) -> Path:
    path = tmp_path / "spec.yaml"
    spec_payload["metrics"][0]["description"] = "Revenue per region"
    save_spec(TransformationSpec.model_validate(spec_payload), path)
    return path


def test_outline_lists_the_blocks_of_a_reference(review_template: Path) -> None:
    result = runner.invoke(app, ["outline", str(review_template)])

    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert lines[:3] == ["review_template.pptx  (review_template)", "", "Page 1"]
    assert lines[3].split() == ["kpi_1", "text", "shape:KPI", "1", "€12.0K"]
    assert "comment  text   shape:Comment" in result.stdout
    assert "Old comment, first line. / Old second line. / Old third l..." in result.stdout
    assert "1 rows, columns Region, Revenue" in result.stdout
    assert "bar, 2 categories, series revenue" in result.stdout
    assert "visual   image  shape:Visual   image/png" in result.stdout


def test_outline_reports_unsupported_files(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")

    result = runner.invoke(app, ["outline", str(path)])

    assert result.exit_code == 1
    assert "Error: Cannot read the structure of notes.txt" in result.stderr


def test_check_binds_inputs_and_prints_metrics(
    spec_file: Path, monthly_workbook: Path, memo_docx: Path, chart_png: Path
) -> None:
    result = runner.invoke(
        app, ["check", str(spec_file), str(monthly_workbook), str(memo_docx), str(chart_png)]
    )

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        "Inputs",
        "  revenue: monthly.xlsx, sheet Revenue, 3 rows",
        "  memo: memo.docx",
        "  chart: chart.png",
        "",
        "Values",
        "  latest_month: 2026-11-01",
        "",
        "revenue_by_region - Revenue per region",
        "region,total",
        "North,255500",
        "South,98250",
    ]


def test_check_formats_values_in_the_output_language(
    tmp_path: Path,
    spec_payload: dict[str, Any],
    monthly_workbook: Path,
    memo_docx: Path,
    chart_png: Path,
) -> None:
    spec_payload["output"]["language"] = "fr"
    spec_payload["metrics"][1]["format"] = "month"
    for name, selector in (("latest", "@latest"), ("previous", "@previous")):
        spec_payload["metrics"].append(
            {
                "name": name,
                "format": "compact_currency",
                "query": {
                    "table": "revenue",
                    "filters": [{"column": "month", "op": "eq", "value": selector}],
                    "aggregations": [{"column": "revenue", "function": "sum"}],
                },
            }
        )
    spec_payload["metrics"].append(
        {
            "name": "change",
            "description": "vs previous month",
            "format": "percent_signed",
            "formula": {"op": "pct_change", "value": "latest", "base": "previous"},
        }
    )
    spec = tmp_path / "spec.yaml"
    save_spec(TransformationSpec.model_validate(spec_payload), spec)

    result = runner.invoke(
        app, ["check", str(spec), str(monthly_workbook), str(memo_docx), str(chart_png)]
    )

    assert result.exit_code == 0, result.output
    values = result.stdout.split("Values\n")[1].split("\n\n")[0].splitlines()
    assert values == [
        "  latest_month: novembre 2026",
        "  latest: 98,2\xa0k\xa0€",
        "  previous: 135,5\xa0k\xa0€",
        "  change: -27,5\xa0%  (vs previous month)",
    ]


def test_check_reports_contract_violations(spec_file: Path, monthly_workbook: Path) -> None:
    result = runner.invoke(app, ["check", str(spec_file), str(monthly_workbook)])

    assert result.exit_code == 1
    assert "Error: Inputs do not match the spec:" in result.stderr
    assert "- memo: no document matching 'memo*.docx'" in result.stderr


def test_check_reports_invalid_specs(tmp_path: Path, sales_csv: Path) -> None:
    spec = tmp_path / "spec.yaml"
    spec.write_text("name: incomplete\n", encoding="utf-8")

    result = runner.invoke(app, ["check", str(spec), str(sales_csv)])

    assert result.exit_code == 1
    assert "Error: spec.yaml is not a valid spec:" in result.stderr


def test_inspect_uses_singular_for_one_page(memo_docx: Path) -> None:
    result = runner.invoke(app, ["inspect", str(memo_docx)])

    assert "memo  (memo.docx, 1 page," in result.stdout


@pytest.fixture
def run_inputs(monthly_workbook: Path, memo_docx: Path, chart_png: Path) -> list[str]:
    return [str(monthly_workbook), str(memo_docx), str(chart_png)]


def test_render_markdown(tmp_path: Path, spec_file: Path, run_inputs: list[str]) -> None:
    out = tmp_path / "review.md"

    result = runner.invoke(app, ["render", str(spec_file), *run_inputs, "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"Wrote {out}"
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Business review\n\n## Overview\n\n- **Latest month**: 2026-11-01\n")
    assert "| region | total |" in text
    assert "![chart.png](review_assets/visual.png)" in text
    assert text.endswith("[summary]\n")


def test_render_pptx_from_a_template(
    tmp_path: Path, spec_payload: dict[str, Any], run_inputs: list[str], review_template: Path
) -> None:
    spec_payload["output"].update({"format": "pptx", "template": review_template.name})
    targets = ["KPI 1", "Regions", "Trend", "Visual", "Comment"]
    for slot, target in zip(spec_payload["output"]["pages"][0]["slots"], targets, strict=True):
        slot["target"] = f"shape:{target}"
    spec = review_template.parent / "spec.yaml"
    save_spec(TransformationSpec.model_validate(spec_payload), spec)
    out = tmp_path / "review.pptx"

    result = runner.invoke(app, ["render", str(spec), *run_inputs, "-o", str(out)])

    assert result.exit_code == 0, result.output
    shapes = {shape.name: shape for shape in pptx.Presentation(str(out)).slides[0].shapes}
    assert shapes["KPI 1"].text_frame.text == "2026-11-01"
    assert shapes["Comment"].text_frame.text == "[summary]"
    assert [cell.text for cell in shapes["Regions"].table.rows[1].cells] == ["North", "255500"]

    markdown = tmp_path / "review.md"
    result = runner.invoke(
        app, ["render", str(spec), *run_inputs, "-o", str(markdown), "--format", "markdown"]
    )
    assert result.exit_code == 0, result.output
    assert "- **Latest month**: 2026-11-01" in markdown.read_text(encoding="utf-8")


def test_render_reports_a_missing_template(
    tmp_path: Path, spec_payload: dict[str, Any], run_inputs: list[str]
) -> None:
    spec_payload["output"].update({"format": "pptx", "template": "missing.pptx"})
    for index, slot in enumerate(spec_payload["output"]["pages"][0]["slots"]):
        slot["target"] = f"shape:Box {index}"
    spec = tmp_path / "spec.yaml"
    save_spec(TransformationSpec.model_validate(spec_payload), spec)

    result = runner.invoke(app, ["render", str(spec), *run_inputs, "-o", str(tmp_path / "o.pptx")])

    assert result.exit_code == 1
    assert "Error: Template 'missing.pptx' not found next to spec.yaml" in result.stderr


def test_render_rejects_unknown_formats(
    tmp_path: Path, spec_file: Path, run_inputs: list[str]
) -> None:
    out = tmp_path / "review.odt"

    result = runner.invoke(
        app, ["render", str(spec_file), *run_inputs, "-o", str(out), "--format", "odt"]
    )

    assert result.exit_code == 1
    assert "Unknown output format 'odt'. Available formats: markdown, pptx" in result.stderr


@dataclass
class FakeModels:
    reply: str = "North leads with 255500."
    requested: list[str | None] = field(default_factory=list)


@pytest.fixture
def scripted(monkeypatch: pytest.MonkeyPatch) -> FakeModels:
    """Replace the real model with one that always gives `reply`."""
    models = FakeModels()

    def fake_chat_model(settings: Any, model: str | None = None) -> ScriptedChatModel:
        models.requested.append(model)
        return ScriptedChatModel(respond=lambda messages: models.reply)

    monkeypatch.setattr(cli, "chat_model", fake_chat_model)
    return models


def test_apply_writes_the_texts(
    tmp_path: Path, spec_file: Path, run_inputs: list[str], scripted: FakeModels
) -> None:
    out = tmp_path / "review.md"

    result = runner.invoke(
        app, ["apply", str(spec_file), *run_inputs, "-o", str(out), "--model", "openai:x"]
    )

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"Wrote {out}"
    assert out.read_text(encoding="utf-8").endswith("North leads with 255500.\n")
    assert scripted.requested == ["openai:x"]


def test_apply_exits_with_2_when_texts_need_a_review(
    tmp_path: Path, spec_file: Path, run_inputs: list[str], scripted: FakeModels
) -> None:
    scripted.reply = "Revenue jumped by 42.5%."
    out = tmp_path / "review.md"

    result = runner.invoke(app, ["apply", str(spec_file), *run_inputs, "-o", str(out)])

    assert result.exit_code == 2
    assert out.exists()
    assert "Review Slot 'summary': These numbers are not in the provided figures: 42.5." in (
        result.stderr
    )


def test_apply_reports_a_missing_provider(
    tmp_path: Path, spec_file: Path, run_inputs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(settings: Any, model: str | None = None) -> None:
        raise ModelError(
            "Model 'anthropic:x' needs its provider package: run `uv sync --extra anthropic`"
        )

    monkeypatch.setattr(cli, "chat_model", missing)

    result = runner.invoke(
        app, ["apply", str(spec_file), *run_inputs, "-o", str(tmp_path / "o.md")]
    )

    assert result.exit_code == 1
    assert "Error: Model 'anthropic:x' needs its provider package" in result.stderr


def test_apply_reports_a_failing_model_call(
    tmp_path: Path, spec_file: Path, run_inputs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class AuthenticationError(Exception):
        pass

    def unauthorized(messages: Any) -> str:
        raise AuthenticationError("invalid x-api-key")

    monkeypatch.setattr(
        cli, "chat_model", lambda settings, model=None: ScriptedChatModel(respond=unauthorized)
    )

    result = runner.invoke(
        app, ["apply", str(spec_file), *run_inputs, "-o", str(tmp_path / "o.md")]
    )

    assert result.exit_code == 1
    assert "Error: the model call failed (AuthenticationError: invalid x-api-key)" in result.stderr


def test_provider_keys_are_read_from_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("ROSETTA_TEST_PROVIDER_KEY=from-file\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ROSETTA_TEST_PROVIDER_KEY", raising=False)

    runner.invoke(app, ["version"])

    assert os.environ.pop("ROSETTA_TEST_PROVIDER_KEY") == "from-file"


def test_variables_already_set_win_over_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("ROSETTA_TEST_PROVIDER_KEY=from-file\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ROSETTA_TEST_PROVIDER_KEY", "from-shell")

    runner.invoke(app, ["version"])

    assert os.environ["ROSETTA_TEST_PROVIDER_KEY"] == "from-shell"
