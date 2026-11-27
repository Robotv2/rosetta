import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatch
from pathlib import Path
from typing import TypeVar

import pandas as pd

from rosetta.catalog import TableCatalog
from rosetta.documents import Document
from rosetta.images import Image
from rosetta.profiling import (
    DocumentProfile,
    ImageProfile,
    LogicalType,
    TableProfile,
    logical_type,
)
from rosetta.readers import InputError, Table
from rosetta.sources import InputSet
from rosetta.spec import ColumnContract, DocumentInput, ImageInput, InputContract, TableInput

_NUMERIC: set[LogicalType] = {"integer", "float"}

_Input = TypeVar("_Input", Table, Document, Image)


class InputContractError(InputError):
    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__(
            "Inputs do not match the spec:\n" + "\n".join(f"- {line}" for line in violations)
        )


@dataclass(frozen=True)
class BoundInputs:
    tables: TableCatalog
    documents: dict[str, Document]
    images: dict[str, Image]


def bind_inputs(contracts: Sequence[InputContract], inputs: InputSet) -> BoundInputs:
    """Give each contract exactly one matching input, checked and converted to declared types."""
    violations: list[str] = []
    tables: list[Table] = []
    documents: dict[str, Document] = {}
    images: dict[str, Image] = {}

    for contract in contracts:
        if isinstance(contract, TableInput):
            table = _single(contract, _matching_tables(contract, inputs.tables), violations)
            if table is not None:
                frame = _conform(contract, table, violations)
                tables.append(replace(table, name=contract.role, frame=frame))
        elif isinstance(contract, DocumentInput):
            candidates = [doc for doc in inputs.documents if _matches(contract, doc.source)]
            document = _single(contract, candidates, violations)
            if document is not None:
                documents[contract.role] = document
        elif isinstance(contract, ImageInput):
            pictures = [image for image in inputs.images if _matches(contract, image.source)]
            picture = _single(contract, pictures, violations)
            if picture is not None:
                images[contract.role] = picture

    if violations:
        raise InputContractError(violations)
    return BoundInputs(tables=TableCatalog(tables), documents=documents, images=images)


def contract_from_profile(
    profile: TableProfile | DocumentProfile | ImageProfile, role: str
) -> InputContract:
    file_pattern = suggest_file_pattern(profile.source.name)
    if isinstance(profile, DocumentProfile):
        return DocumentInput(role=role, kind="document", file_pattern=file_pattern)
    if isinstance(profile, ImageProfile):
        return ImageInput(role=role, kind="image", file_pattern=file_pattern)
    return TableInput(
        role=role,
        kind="table",
        file_pattern=file_pattern,
        sheet=profile.sheet,
        columns=[
            ColumnContract(name=column.name, dtype=column.dtype) for column in profile.columns
        ],
    )


def suggest_file_pattern(file_name: str) -> str:
    """Replace runs of digits (dates, versions, counters) so the pattern matches future files."""
    path = Path(file_name)
    return re.sub(r"\d+(?:[-_. ]*\d+)*", "*", path.stem) + path.suffix.lower()


def _matches(contract: InputContract, path: Path) -> bool:
    return fnmatch(path.name.lower(), contract.file_pattern.lower())


def _matching_tables(contract: TableInput, tables: list[Table]) -> list[Table]:
    return [
        table
        for table in tables
        if _matches(contract, table.source) and contract.sheet in (None, table.sheet)
    ]


def _single(
    contract: InputContract, candidates: list[_Input], violations: list[str]
) -> _Input | None:
    if len(candidates) == 1:
        return candidates[0]
    target = f"{contract.kind} matching '{contract.file_pattern}'"
    if isinstance(contract, TableInput) and contract.sheet:
        target += f" with a sheet '{contract.sheet}'"
    if not candidates:
        violations.append(f"{contract.role}: no {target}")
    else:
        found = ", ".join(candidate.name for candidate in candidates)
        violations.append(f"{contract.role}: several inputs match ({found}), expected one {target}")
    return None


def _conform(contract: TableInput, table: Table, violations: list[str]) -> pd.DataFrame:
    frame = table.frame.copy()
    for column in contract.columns:
        if column.name not in frame.columns:
            if column.required:
                available = ", ".join(str(name) for name in frame.columns)
                violations.append(
                    f"{contract.role}: missing column '{column.name}' in {table.source.name} "
                    f"(found {available})"
                )
            continue
        converted = _convert(frame[column.name], column)
        if converted is None:
            actual = logical_type(frame[column.name])
            violations.append(
                f"{contract.role}: column '{column.name}' is {actual}, expected {column.dtype}"
            )
        else:
            frame[column.name] = converted
    return frame


def _convert(values: pd.Series, column: ColumnContract) -> pd.Series | None:
    actual = logical_type(values)
    if actual == column.dtype or {actual, column.dtype} <= _NUMERIC:
        return values
    if column.dtype == "string":
        return values.map(lambda value: value if pd.isna(value) else str(value))
    if column.dtype == "date" and actual == "string":
        try:
            return pd.to_datetime(values)
        except (ValueError, TypeError):
            return None
    return None
