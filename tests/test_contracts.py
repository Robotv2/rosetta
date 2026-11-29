import shutil
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from conftest import text_only_output

from rosetta.contracts import (
    InputContractError,
    bind_inputs,
    contract_from_profile,
    suggest_file_pattern,
)
from rosetta.profiling import profile_document, profile_image, profile_table
from rosetta.sources import load_inputs
from rosetta.spec import TableInput, TransformationSpec


@pytest.fixture
def spec(spec_payload: dict[str, Any]) -> TransformationSpec:
    return TransformationSpec.model_validate(spec_payload)


@pytest.fixture
def renamed_inputs(
    tmp_path: Path, monthly_workbook: Path, memo_docx: Path, chart_png: Path
) -> list[Path]:
    folder = tmp_path / "next_run"
    folder.mkdir()
    return [
        Path(shutil.copy(monthly_workbook, folder / "Monthly_2026_12.xlsx")),
        Path(shutil.copy(memo_docx, folder / "memo-final.docx")),
        Path(shutil.copy(chart_png, folder / "chart_v2.png")),
    ]


def test_inputs_are_bound_by_role(spec: TransformationSpec, renamed_inputs: list[Path]) -> None:
    bound = bind_inputs(spec.inputs, load_inputs(renamed_inputs))

    assert bound.tables.names() == ["revenue"]
    assert bound.tables.get("revenue").sheet == "Revenue"
    assert bound.documents["memo"].source.name == "memo-final.docx"
    assert bound.images["chart"].source.name == "chart_v2.png"


def test_every_violation_is_reported(spec: TransformationSpec, tmp_path: Path) -> None:
    frame = pd.DataFrame({"Month": ["2026-12-01"], "region": [1], "revenue": ["n/a"]})
    workbook = tmp_path / "monthly.xlsx"
    frame.to_excel(workbook, sheet_name="Revenue", index=False)
    memos = [tmp_path / "memo_a.md", tmp_path / "memo_b.md"]
    for memo in memos:
        memo.write_text("draft")

    with pytest.raises(InputContractError) as error:
        bind_inputs(spec.inputs, load_inputs([workbook, *memos]))

    assert error.value.violations == [
        "revenue: missing column 'month' in monthly.xlsx (found Month, region, revenue)",
        "revenue: column 'revenue' is string, expected float",
        "memo: no document matching 'memo*.docx'",
        "chart: no image matching 'chart*.png'",
    ]
    assert str(error.value).startswith("Inputs do not match the spec:\n- revenue: missing")


def test_ambiguous_match_lists_candidates(
    spec_payload: dict[str, Any], tmp_path: Path, chart_png: Path
) -> None:
    spec_payload["inputs"][2]["file_pattern"] = "*.png"
    spec = TransformationSpec.model_validate(spec_payload)
    logo = shutil.copy(chart_png, tmp_path / "logo.png")

    with pytest.raises(InputContractError) as error:
        bind_inputs(spec.inputs[2:], load_inputs([chart_png, Path(logo)]))

    assert error.value.violations == [
        "chart: several inputs match (chart, logo), expected one image matching '*.png'"
    ]


def test_sheet_narrows_table_matches(spec_payload: dict[str, Any], monthly_workbook: Path) -> None:
    spec_payload["inputs"][0]["sheet"] = "Missing"
    spec = TransformationSpec.model_validate(spec_payload)

    with pytest.raises(InputContractError) as error:
        bind_inputs(spec.inputs[:1], load_inputs([monthly_workbook]))

    assert error.value.violations == [
        "revenue: no table matching 'monthly*.xlsx' with a sheet 'Missing'"
    ]


def test_csv_dates_and_codes_are_converted(spec_payload: dict[str, Any], tmp_path: Path) -> None:
    spec_payload["inputs"] = [
        {
            "role": "revenue",
            "kind": "table",
            "file_pattern": "*.csv",
            "columns": [
                {"name": "month", "dtype": "date"},
                {"name": "region", "dtype": "string"},
                {"name": "revenue", "dtype": "float"},
                {"name": "comment", "dtype": "string", "required": False},
            ],
        }
    ]
    spec_payload["output"] = text_only_output()
    spec = TransformationSpec.model_validate(spec_payload)
    path = tmp_path / "revenue.csv"
    path.write_text("month,region,revenue\n2026-11-01,75,10\n2026-12-01,13,12\n", encoding="utf-8")

    frame = bind_inputs(spec.inputs, load_inputs([path])).tables.get("revenue").frame

    assert pd.api.types.is_datetime64_any_dtype(frame["month"])
    assert frame["region"].tolist() == ["75", "13"]
    assert frame["revenue"].tolist() == [10, 12]


def test_unparseable_dates_are_a_violation(spec_payload: dict[str, Any], tmp_path: Path) -> None:
    spec_payload["inputs"][0]["file_pattern"] = "*.csv"
    spec_payload["inputs"][0].pop("sheet")
    spec = TransformationSpec.model_validate(spec_payload)
    path = tmp_path / "revenue.csv"
    path.write_text("month,region,revenue\nsoon,North,10\n", encoding="utf-8")

    with pytest.raises(InputContractError) as error:
        bind_inputs(spec.inputs[:1], load_inputs([path]))

    assert error.value.violations == ["revenue: column 'month' is string, expected date"]


@pytest.mark.parametrize(
    ("file_name", "pattern"),
    [
        ("ventes_2026_10.xlsx", "ventes_*.xlsx"),
        ("Report-2026-11-30.PDF", "Report-*.pdf"),
        ("deck v3 final.pptx", "deck v* final.pptx"),
        ("memo.docx", "memo.docx"),
    ],
)
def test_suggest_file_pattern(file_name: str, pattern: str) -> None:
    assert suggest_file_pattern(file_name) == pattern


def test_contracts_from_profiles_bind_back_to_their_inputs(
    tmp_path: Path, monthly_workbook: Path, report_pdf: Path, chart_png: Path
) -> None:
    workbook = Path(shutil.copy(monthly_workbook, tmp_path / "monthly_2026_11.xlsx"))
    inputs = load_inputs([workbook, report_pdf, chart_png])

    contracts = [
        contract_from_profile(profile_table(inputs.tables[0]), "revenue"),
        contract_from_profile(profile_document(inputs.documents[0]), "report"),
        contract_from_profile(profile_image(inputs.images[0]), "chart"),
    ]

    table_contract = contracts[0]
    assert isinstance(table_contract, TableInput)
    assert (table_contract.file_pattern, table_contract.sheet) == ("monthly_*.xlsx", "Revenue")
    assert [(c.name, c.dtype) for c in table_contract.columns] == [
        ("month", "date"),
        ("region", "string"),
        ("revenue", "integer"),
    ]
    assert [contract.kind for contract in contracts] == ["table", "document", "image"]

    bound = bind_inputs(contracts, inputs)

    assert bound.tables.names() == ["revenue"]
    assert list(bound.documents) == ["report"]
    assert list(bound.images) == ["chart"]
