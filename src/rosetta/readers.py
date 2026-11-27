import csv
import io
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

_SNIFF_SIZE = 64 * 1024
_EXCEL_SUFFIXES = {".xlsx", ".xlsm"}


class UnsupportedFormatError(ValueError):
    pass


@dataclass(frozen=True)
class Table:
    name: str
    source: Path
    sheet: str | None
    frame: pd.DataFrame


def read_tables(path: Path) -> list[Table]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return [Table(name=path.stem, source=path, sheet=None, frame=_read_csv(path))]
    if suffix in _EXCEL_SUFFIXES:
        return _read_workbook(path)
    raise UnsupportedFormatError(f"Unsupported file type '{suffix}' for {path.name}")


def _read_workbook(path: Path) -> list[Table]:
    sheets = pd.read_excel(path, sheet_name=None)
    tables = []
    for sheet, frame in sheets.items():
        frame = frame.dropna(how="all").dropna(axis="columns", how="all")
        if frame.empty:
            continue
        tables.append(
            Table(name=f"{path.stem}/{sheet}", source=path, sheet=str(sheet), frame=frame)
        )
    return tables


def _read_csv(path: Path) -> pd.DataFrame:
    text = _decode(path.read_bytes())
    separator = _sniff_separator(text)
    decimal = "," if separator == ";" else "."
    return pd.read_csv(io.StringIO(text), sep=separator, decimal=decimal)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _sniff_separator(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:_SNIFF_SIZE], delimiters=",;\t|").delimiter
    except csv.Error:
        return ","
