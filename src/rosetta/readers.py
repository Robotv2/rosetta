from dataclasses import dataclass
from pathlib import Path

import pandas as pd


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
    raise UnsupportedFormatError(f"Unsupported file type '{suffix}' for {path.name}")


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)
