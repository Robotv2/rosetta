import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

import pandas as pd

_SNIFF_SIZE = 64 * 1024
_EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
_HEADER_SEARCH_ROWS = 10

TABLE_SUFFIXES = {".csv", *_EXCEL_SUFFIXES}


class InputError(ValueError):
    pass


class UnsupportedFormatError(InputError):
    pass


class UnreadableFileError(InputError):
    pass


@dataclass(frozen=True)
class Table:
    name: str
    source: Path
    sheet: str | None
    frame: pd.DataFrame


def read_tables(path: Path) -> list[Table]:
    suffix = path.suffix.lower()
    if suffix not in TABLE_SUFFIXES:
        raise UnsupportedFormatError(f"Unsupported file type '{suffix}' for {path.name}")
    try:
        if suffix == ".csv":
            return [Table(name=path.stem, source=path, sheet=None, frame=_read_csv(path))]
        return _read_workbook(path)
    except (ValueError, BadZipFile) as error:
        raise UnreadableFileError(f"{path.name} could not be read as a table: {error}") from error


def _read_workbook(path: Path) -> list[Table]:
    sheets = pd.read_excel(path, sheet_name=None, header=None)
    tables = []
    for sheet, raw in sheets.items():
        raw = raw.dropna(how="all").dropna(axis="columns", how="all")
        if raw.empty:
            continue
        frame = _apply_header(raw)
        tables.append(
            Table(name=f"{path.stem}/{sheet}", source=path, sheet=str(sheet), frame=frame)
        )
    return tables


def _apply_header(raw: pd.DataFrame) -> pd.DataFrame:
    header_row = _detect_header_row(raw)
    if header_row is None:
        frame = raw.reset_index(drop=True)
        frame.columns = pd.Index(_normalize_columns([None] * raw.shape[1]))
    else:
        frame = raw.iloc[header_row + 1 :].reset_index(drop=True)
        frame.columns = pd.Index(_normalize_columns(raw.iloc[header_row].tolist()))
    return _restore_integers(frame.infer_objects())


def _restore_integers(frame: pd.DataFrame) -> pd.DataFrame:
    # Blank title cells force float columns; once they are dropped, whole numbers can be ints again.
    for column in frame.columns:
        values = frame[column]
        is_complete_float = pd.api.types.is_float_dtype(values) and values.notna().all()
        if is_complete_float and (values % 1 == 0).all():
            frame[column] = values.astype("int64")
    return frame


def _detect_header_row(raw: pd.DataFrame) -> int | None:
    """Skip title lines above the table: the header is the first row filling half the width.

    A row made only of numbers or dates is data, which means the sheet has no header.
    """
    min_filled = (raw.shape[1] + 1) // 2
    for position in range(min(_HEADER_SEARCH_ROWS, len(raw))):
        cells = raw.iloc[position].dropna().tolist()
        if len(cells) >= min_filled:
            return position if any(isinstance(cell, str) for cell in cells) else None
    return None


def _normalize_columns(labels: list[Any]) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, label in enumerate(labels, start=1):
        name = "" if pd.isna(label) else str(label).strip()
        name = name or f"col_{index}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
        names.append(name)
    return names


def _read_csv(path: Path) -> pd.DataFrame:
    text = decode_text(path.read_bytes())
    separator = _sniff_separator(text)
    decimal = "," if separator == ";" else "."
    return pd.read_csv(io.StringIO(text), sep=separator, decimal=decimal)


def decode_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _sniff_separator(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:_SNIFF_SIZE], delimiters=",;\t|").delimiter
    except csv.Error:
        return ","
