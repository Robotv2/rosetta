from pathlib import Path

import pandas as pd
import pytest
from PIL import Image as PILImage

from rosetta.examples import LearnError, draft_contracts, role_name
from rosetta.sources import load_inputs
from rosetta.spec import DocumentInput, ImageInput, TableInput


def make_example(folder: Path, month: str, memo: str | None = "board_memo_v2.md") -> Path:
    folder.mkdir()
    (folder / f"sales_{month}.csv").write_text(
        "month,region,revenue\n2026-10-01,North,4800.5\n2026-11-01,South,3600\n",
        encoding="utf-8",
    )
    if memo is not None:
        (folder / memo).write_text("A new contract was signed.", encoding="utf-8")
    PILImage.new("RGB", (8, 8)).save(folder / "revenue_chart.png")
    return folder


def test_contracts_come_from_the_first_example_and_fit_every_example(tmp_path: Path) -> None:
    november = make_example(tmp_path / "november", "2026_11")
    december = make_example(tmp_path / "december", "2026_12", memo="board_memo_v3.md")

    contracts = draft_contracts([load_inputs([november]), load_inputs([december])])

    sales, memo, chart = contracts
    assert isinstance(sales, TableInput)
    assert (sales.role, sales.file_pattern) == ("sales", "sales_*.csv")
    assert [(column.name, column.dtype) for column in sales.columns] == [
        ("month", "string"),
        ("region", "string"),
        ("revenue", "float"),
    ]
    assert memo == DocumentInput(
        role="board_memo", kind="document", file_pattern="board_memo_v*.md"
    )
    assert chart == ImageInput(role="revenue_chart", kind="image", file_pattern="revenue_chart.png")


def test_examples_with_different_files_are_rejected(tmp_path: Path) -> None:
    november = make_example(tmp_path / "november", "2026_11")
    december = make_example(tmp_path / "december", "2026_12", memo=None)

    with pytest.raises(LearnError) as error:
        draft_contracts([load_inputs([november]), load_inputs([december])])

    assert str(error.value) == (
        "The examples do not share the same kind of files:\n"
        "- example 2: board_memo: no document matching 'board_memo_v*.md'"
    )


def test_sheets_of_one_workbook_get_their_own_roles(tmp_path: Path) -> None:
    path = tmp_path / "monthly_2026.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"revenue": [1.0]}).to_excel(writer, sheet_name="Revenue", index=False)
        pd.DataFrame({"fte": [2]}).to_excel(writer, sheet_name="Head count", index=False)

    contracts = draft_contracts([load_inputs([path])])

    assert [(contract.role, contract.file_pattern) for contract in contracts] == [
        ("monthly_revenue", "monthly_*.xlsx"),
        ("monthly_head_count", "monthly_*.xlsx"),
    ]


def test_learning_needs_an_example() -> None:
    with pytest.raises(LearnError, match="at least one example"):
        draft_contracts([])


@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("board_memo_v2.docx", "board_memo"),
        ("sales_2026_11.xlsx", "sales"),
        ("Q3 Review.pptx", "Review"),
        ("2026-11.csv", "2026_11"),
    ],
)
def test_role_names_keep_the_stable_words(name: str, role: str) -> None:
    assert role_name(Path(name)) == role
