import math

import numpy as np
import pandas as pd
import pytest

from rosetta.formatting import MISSING, format_value

NBSP = "\xa0"
NNBSP = chr(0x202F)


@pytest.mark.parametrize(
    ("value", "style", "english", "french"),
    [
        (1234567.891, "number", "1,234,567.89", f"1{NNBSP}234{NNBSP}567,89"),
        (1234.5, "integer", "1,234", f"1{NNBSP}234"),
        (1234567, "compact", "1.2M", f"1,2{NBSP}M"),
        (1234.5, "currency", "€1,234.50", f"1{NNBSP}234,50{NBSP}€"),
        (1234567, "compact_currency", "€1.2M", f"1,2{NBSP}M{NBSP}€"),
        (0.0834, "percent", "8.3%", f"8,3{NBSP}%"),
        (0.0834, "percent_signed", "+8.3%", f"+8,3{NBSP}%"),
        (-0.27, "percent_signed", "-27.0%", f"-27,0{NBSP}%"),
        (pd.Timestamp("2026-11-01"), "date", "Nov 1, 2026", "1 nov. 2026"),
        (pd.Timestamp("2026-11-01"), "month", "November 2026", "novembre 2026"),
        ("2026-11-01", "month", "November 2026", "novembre 2026"),
    ],
)
def test_formats_follow_the_language(value: object, style: str, english: str, french: str) -> None:
    assert format_value(value, style, "en") == english  # type: ignore[arg-type]
    assert format_value(value, style, "fr") == french  # type: ignore[arg-type]


def test_numpy_values_are_accepted() -> None:
    assert format_value(np.int64(1500), "integer") == "1,500"
    assert format_value(np.float64(0.5), "percent") == "50.0%"


def test_currency_code_is_configurable() -> None:
    assert format_value(99.5, "currency", "en", currency="USD") == "$99.50"


@pytest.mark.parametrize("value", [None, math.nan, pd.NaT, np.float64("nan")])
def test_missing_values(value: object) -> None:
    assert format_value(value, "percent") == MISSING


@pytest.mark.parametrize(
    ("value", "style", "message"),
    [
        ("North", "number", "Cannot format 'North' as a number"),
        (True, "integer", "Cannot format True as a number"),
        (42, "date", "Cannot format 42 as a date"),
        ("soon", "month", "Cannot format 'soon' as a date"),
    ],
)
def test_incompatible_values_are_rejected(value: object, style: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        format_value(value, style)  # type: ignore[arg-type]


def test_unknown_language() -> None:
    with pytest.raises(ValueError, match="Unknown language 'zz'"):
        format_value(1, "number", "zz")


def test_regional_language_codes() -> None:
    assert format_value(0.5, "percent", "fr-CA") == f"50,0{NBSP}%"
