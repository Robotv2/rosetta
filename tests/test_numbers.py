from decimal import Decimal

import pytest

from rosetta.numbers import check_text, extract_numbers

NBSP, NNBSP = "\xa0", chr(0x202F)


def values(text: str, language: str) -> list[set[Decimal]]:
    return [
        {reading.value for reading in number.readings} for number in extract_numbers(text, language)
    ]


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        (
            f"8,4{NBSP}k{NBSP}€ et -50,9{NBSP}%",
            "fr",
            [{Decimal("8.4")}, {Decimal("50.9")}],
        ),
        (f"1{NNBSP}234,5 ventes", "fr", [{Decimal("1234.5")}]),
        ("€4,800 and 12.5%", "en", [{Decimal("4800")}, {Decimal("12.5")}]),
        ("North reached 8401.5", "fr", [{Decimal("8401.5")}]),
        ("Q3 results, COVID-19", "en", [{Decimal("19")}]),
    ],
)
def test_extract_numbers(text: str, language: str, expected: list[set[Decimal]]) -> None:
    assert values(text, language) == expected


FIGURES_FR = [f"- ca: 8,4{NBSP}k{NBSP}€", f"- evolution: -50,9{NBSP}%", "| North | 4800.0 |"]


@pytest.mark.parametrize(
    "text",
    [
        f"Le chiffre d'affaires atteint 8,4{NBSP}k{NBSP}€, en baisse de 50,9{NBSP}%.",
        "Le chiffre d'affaires recule de 51 % sur le mois.",
        "Le Nord pèse 4800 € et 3 régions progressent.",
        "Le Nord pèse 4 800 €.",
    ],
)
def test_supported_numbers_pass(text: str) -> None:
    assert check_text(text, FIGURES_FR, "fr", max_chars=None) == []


def test_invented_numbers_are_listed_once() -> None:
    problems = check_text(
        "Hausse de 12,3 % puis encore 12,3 %, pour 9 999 €.", FIGURES_FR, "fr", max_chars=None
    )

    assert problems == [
        "These numbers are not in the provided figures: 12,3, 9 999. "
        "Use only the figures you were given, written exactly as provided."
    ]


def test_dates_and_years_from_the_context_are_accepted() -> None:
    context = ["- latest_month: novembre 2026", "| 2026-11-01 | 8401.5 |"]

    assert check_text("En novembre 2026, le 2026-11-01 précisément.", context, "fr", None) == []


def test_rounding_must_match_the_cited_precision() -> None:
    assert check_text("Down 50.9%", ["-50.94%"], "en", None) == []
    assert check_text("Down 50.8%", ["-50.94%"], "en", None) != []


def test_small_counts_are_tolerated() -> None:
    assert check_text("Top 3 products over 10 weeks", [], "en", None) == []
    assert check_text("Top 11 products", [], "en", None) != []


def test_length_and_emptiness() -> None:
    assert check_text("Stable.", [], "en", max_chars=5) == [
        "The text has 7 characters; the limit is 5."
    ]
    assert check_text("  ", [], "en", max_chars=None) == ["The text is empty."]


def test_identifiers_must_not_be_written() -> None:
    names = ["latest_revenue", "revenue_by_region", "month"]

    assert check_text(
        "Revenue reached a latest_revenue of €8.4K.", ["€8.4K"], "en", None, names
    ) == [
        "These identifiers must not appear in the text: latest_revenue. "
        "Describe the figures in plain words."
    ]
    assert check_text("Latest revenue by month: €8.4K.", ["€8.4K"], "en", None, names) == []
