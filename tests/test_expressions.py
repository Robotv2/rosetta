import math

import pytest

from rosetta.expressions import ExpressionError, evaluate, names_in, rename

VALUES = {"revenue": 200.0, "cost": 150.0, "target": 0.0}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("(revenue - cost) / revenue", 0.25),
        ("revenue - cost / revenue", 199.25),
        ("revenue * 2 + -cost", 250.0),
        ("+revenue / 4", 50.0),
        ("1 - cost / revenue", 0.25),
    ],
)
def test_arithmetic_over_named_figures(text: str, expected: float) -> None:
    assert evaluate(text, VALUES) == pytest.approx(expected)


def test_a_division_by_zero_is_a_missing_figure() -> None:
    assert math.isnan(evaluate("revenue / target - 1", VALUES))


def test_names_are_listed_once_in_order() -> None:
    assert names_in("(revenue - cost) / revenue") == ["revenue", "cost"]


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os').system('dir')",
        "revenue.real",
        "revenue[0]",
        "revenue ** 2",
        "revenue > cost",
        "'text'",
        "True + 1",
        "(lambda: 1)()",
        "revenue if cost else target",
        "abs(revenue)",
    ],
)
def test_anything_but_arithmetic_is_refused(text: str) -> None:
    with pytest.raises(ExpressionError):
        evaluate(text, VALUES)


def test_syntax_errors_and_unknown_names_are_explained() -> None:
    with pytest.raises(ExpressionError, match="is not a valid expression"):
        names_in("(revenue - cost")
    with pytest.raises(ExpressionError, match="reads unknown figure 'margin'"):
        evaluate("margin * 2", VALUES)


def test_names_can_be_renamed() -> None:
    assert rename("(latest - previous) / previous", {"latest": "kpi_1"}) == (
        "(kpi_1 - previous) / previous"
    )
