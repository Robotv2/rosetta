import math
from datetime import date, datetime
from typing import Any, Literal

from babel import Locale, UnknownLocaleError
from babel.dates import format_date
from babel.numbers import (
    format_compact_currency,
    format_compact_decimal,
    format_currency,
    format_decimal,
    format_percent,
)

ValueFormat = Literal[
    "number",
    "integer",
    "compact",
    "currency",
    "compact_currency",
    "percent",
    "percent_signed",
    "date",
    "month",
]

MISSING = "n/a"


def format_value(
    value: Any, style: ValueFormat, language: str = "en", currency: str = "EUR"
) -> str:
    """Format a computed figure the way it should read in a document of the given language."""
    if _is_missing(value):
        return MISSING
    locale = _locale(language)
    if style in ("date", "month"):
        day = _as_date(value)
        return format_date(day, format="medium" if style == "date" else "MMMM y", locale=locale)

    number = _as_number(value)
    match style:
        case "number":
            return format_decimal(number, format="#,##0.##", locale=locale)
        case "integer":
            return format_decimal(round(number), format="#,##0", locale=locale)
        case "compact":
            return format_compact_decimal(number, locale=locale, fraction_digits=1)
        case "currency":
            return format_currency(number, currency, locale=locale)
        case "compact_currency":
            return format_compact_currency(number, currency, locale=locale, fraction_digits=1)
        case "percent":
            return format_percent(number, format=_percent_pattern(locale), locale=locale)
        case "percent_signed":
            pattern = _percent_pattern(locale)
            return format_percent(number, format=f"+{pattern};-{pattern}", locale=locale)
    raise ValueError(f"Unknown format '{style}'")


def _locale(language: str) -> Locale:
    try:
        return Locale.parse(language.replace("-", "_"))
    except (UnknownLocaleError, ValueError) as error:
        raise ValueError(f"Unknown language '{language}'") from error


def _percent_pattern(locale: Locale) -> str:
    # Keep the language's own spacing around '%' and add one decimal.
    pattern: str = locale.percent_formats[None].pattern
    return pattern.replace("0", "0.0", 1)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(math.isnan(value))
    except TypeError:
        return str(value) == "NaT"


def _as_number(value: Any) -> float:
    if isinstance(value, bool | str) or not hasattr(value, "__float__"):
        raise ValueError(f"Cannot format {value!r} as a number")
    return float(value)


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            pass
    raise ValueError(f"Cannot format {value!r} as a date")
