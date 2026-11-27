import math
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel

from rosetta.readers import Table

LogicalType = Literal["boolean", "integer", "float", "date", "string"]

_EXAMPLE_COUNT = 3


class ColumnProfile(BaseModel):
    name: str
    dtype: LogicalType
    non_null: int
    unique: int
    examples: list[str]
    minimum: int | float | str | None = None
    maximum: int | float | str | None = None
    mean: float | None = None


class TableProfile(BaseModel):
    name: str
    source: Path
    sheet: str | None
    rows: int
    columns: list[ColumnProfile]
    sample: list[dict[str, str]]


def profile_table(table: Table, sample_rows: int = 5) -> TableProfile:
    frame = table.frame
    return TableProfile(
        name=table.name,
        source=table.source,
        sheet=table.sheet,
        rows=len(frame),
        columns=[profile_column(str(name), frame[name]) for name in frame.columns],
        sample=[
            {str(key): format_value(value) for key, value in row.items()}
            for row in frame.head(sample_rows).to_dict(orient="records")
        ],
    )


def profile_column(name: str, values: pd.Series) -> ColumnProfile:
    dtype = logical_type(values)
    present = values.dropna()
    profile = ColumnProfile(
        name=name,
        dtype=dtype,
        non_null=len(present),
        unique=present.nunique(),
        examples=[format_value(value) for value in present.unique()[:_EXAMPLE_COUNT]],
    )
    if present.empty:
        return profile
    if dtype == "integer":
        profile.minimum = int(present.min())
        profile.maximum = int(present.max())
        profile.mean = round(float(present.mean()), 4)
    elif dtype == "float":
        profile.minimum = float(present.min())
        profile.maximum = float(present.max())
        profile.mean = round(float(present.mean()), 4)
    elif dtype == "date":
        profile.minimum = format_value(present.min())
        profile.maximum = format_value(present.max())
    return profile


def logical_type(values: pd.Series) -> LogicalType:
    if pd.api.types.is_bool_dtype(values):
        return "boolean"
    if pd.api.types.is_integer_dtype(values):
        return "integer"
    if pd.api.types.is_float_dtype(values):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(values):
        return "date"
    return "string"


def format_value(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NaT:
        return ""
    if isinstance(value, datetime):
        is_midnight = (value.hour, value.minute, value.second) == (0, 0, 0)
        return value.date().isoformat() if is_midnight else value.isoformat()
    if isinstance(value, float):
        return str(round(value, 4))
    return str(value)
