from typing import get_args

import pytest
from sales_examples import example

from rosetta.figures import (
    FORMATS,
    Candidate,
    InlineExpression,
    check_figure,
    locales_for,
)
from rosetta.formatting import ValueFormat
from rosetta.output import ChartBlock, OutputDocument, Page, TableBlock, TextBlock, ValueBlock
from rosetta.query import Aggregation, Filter, TableQuery

LATEST = Filter(column="month", op="eq", value="@latest")
PREVIOUS = Filter(column="month", op="eq", value="@previous")
REVENUE = Aggregation(column="revenue", function="sum", alias="revenue")


def test_every_value_format_is_tried() -> None:
    assert set(FORMATS) - {None} == set(get_args(ValueFormat))


def test_a_value_must_read_the_same_in_every_example() -> None:
    examples = [
        example("november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€8.4K")]),
        example("december", [4800, 3600.5, 8600, 4600], [TextBlock(slot="kpi", text="€13.2K")]),
    ]
    latest = Candidate(query=TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]))

    check = check_figure(latest, examples, "kpi", locales_for(e.reference for e in examples))

    assert check.ok
    assert check.fits[("en", "EUR")] == (frozenset({"compact_currency"}),)
    assert ("fr", "EUR") not in check.fits
    assert check.report() == (
        "november: computed 8400.5; reference '€8.4K'; match\n"
        "december: computed 13200.0; reference '€13.2K'; match\n"
        "MATCH on every example."
    )


def test_a_figure_right_on_one_example_only_is_rejected() -> None:
    examples = [
        example("november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€8.4K")]),
        example("december", [4800, 3600.5, 8600, 4600], [TextBlock(slot="kpi", text="€13.2K")]),
    ]
    north = Candidate(
        query=TableQuery(
            table="sales",
            filters=[Filter(column="revenue", op="gt", value=0)],
            aggregations=[Aggregation(column="revenue", function="max")],
        )
    )

    check = check_figure(north, examples, "kpi", [("en", "EUR")])

    assert not check.ok
    assert (
        check.lines[0]
        == "november: computed 9000.0; reference '€8.4K'; no match, no display gives this text"
    )
    assert check.report().endswith("NO MATCH.")


def test_a_formula_reproduces_a_signed_change() -> None:
    examples = [
        example("november", [9000, 8100, 4800, 3600.5], [ValueBlock(slot="change", text="-50.9%")]),
        example("december", [4800, 3600.5, 8600, 4600], [ValueBlock(slot="change", text="+57.1%")]),
    ]
    change = Candidate(
        formula=InlineExpression(
            expression="(latest - previous) / previous",
            figures={
                "latest": TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]),
                "previous": TableQuery(table="sales", filters=[PREVIOUS], aggregations=[REVENUE]),
            },
        )
    )

    check = check_figure(change, examples, "change", [("en", "EUR")])

    assert check.fits == {("en", "EUR"): (frozenset({"percent_signed"}),)}
    metrics = change.metrics("revenue_change")
    assert [metric.name for metric in metrics] == [
        "revenue_change_latest",
        "revenue_change_previous",
        "revenue_change",
    ]
    assert metrics[-1].formula is not None
    assert metrics[-1].formula.expression == (
        "(revenue_change_latest - revenue_change_previous) / revenue_change_previous"
    )


def test_tables_match_cell_by_cell() -> None:
    table = TableBlock(
        slot="regions", columns=["Region", "Revenue"], rows=[["North", "€4.8K"], ["South", "€3.6K"]]
    )
    by_region = Candidate(
        query=TableQuery(
            table="sales", filters=[LATEST], group_by=["region"], aggregations=[REVENUE]
        )
    )

    check = check_figure(
        by_region,
        [example("november", [9000, 8100, 4800, 3600.5], [table])],
        "regions",
        [("en", "EUR")],
    )

    assert check.fits == {("en", "EUR"): (frozenset({None}), frozenset({"compact_currency"}))}


def test_tables_of_another_size_are_explained() -> None:
    table = TableBlock(slot="regions", columns=["Region", "Revenue"], rows=[["North", "€4.8K"]])
    by_region = Candidate(
        query=TableQuery(
            table="sales", filters=[LATEST], group_by=["region"], aggregations=[REVENUE]
        )
    )

    check = check_figure(
        by_region,
        [example("november", [9000, 8100, 4800, 3600.5], [table])],
        "regions",
        [("en", "EUR")],
    )

    assert not check.ok
    assert check.lines[0].endswith("no match, the table has 1x2 cells")


def test_charts_match_their_values_and_category_labels() -> None:
    chart = ChartBlock(
        slot="trend",
        categories=["October 2026", "November 2026"],
        series={"revenue": [17100.0, 8400.5]},
    )
    by_month = Candidate(
        query=TableQuery(table="sales", group_by=["month"], aggregations=[REVENUE])
    )

    check = check_figure(
        by_month,
        [example("november", [9000, 8100, 4800, 3600.5], [chart])],
        "trend",
        [("en", "EUR")],
    )

    assert check.fits == {("en", "EUR"): (frozenset({"month"}), frozenset({None}))}


def test_query_errors_are_reported_to_the_searcher() -> None:
    broken = Candidate(
        query=TableQuery(table="sales", aggregations=[Aggregation(column="units", function="sum")])
    )

    check = check_figure(
        broken,
        [example("november", [1, 2, 3, 4], [TextBlock(slot="kpi", text="10")])],
        "kpi",
        [("en", "EUR")],
    )

    assert not check.ok
    assert "Unknown column(s) ['units']" in check.lines[0]


def test_candidates_need_exactly_one_source() -> None:
    with pytest.raises(ValueError, match="exactly one of 'query' or 'formula'"):
        Candidate()


def test_locales_follow_the_currency_symbols_of_the_references() -> None:
    reference = OutputDocument("Review", "", [Page("", [TextBlock(slot="a", text="$1.2K and £3")])])

    locales = locales_for([reference])

    assert ("en", "USD") in locales and ("fr", "GBP") in locales
    assert all(currency != "EUR" for _, currency in locales)


BY_MONTH = TableQuery(
    table="sales",
    filters=[Filter(column="region", op="eq", value="North")],
    group_by=["month"],
    aggregations=[REVENUE],
)


def test_a_grouped_figure_for_one_value_is_told_to_add_up_its_rows() -> None:
    november = example(
        "november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€13.8K")]
    )

    check = check_figure(Candidate(query=BY_MONTH), [november], "kpi", [("en", "EUR")])

    assert check.report() == (
        "november: computed 2x2: 2026-10-01, 9000.0 | 2026-11-01, 4800.0; reference '€13.8K'; "
        "no match, a single value is needed, got 2x2\n"
        "This block shows one value: remove group_by (month) to add up these rows, "
        "or filter month down to one row.\n"
        "NO MATCH."
    )


def test_raw_rows_for_one_value_are_told_to_aggregate() -> None:
    november = example(
        "november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€8.4K")]
    )
    rows = Candidate(query=TableQuery(table="sales", columns=["revenue"]))

    check = check_figure(rows, [november], "kpi", [("en", "EUR")])

    assert (
        check.advice == "This block shows one value: add an aggregation such as sum, mean or count."
    )


def test_a_single_value_for_a_table_is_told_which_column_to_group_by() -> None:
    table = TableBlock(
        slot="regions", columns=["Region", "Revenue"], rows=[["North", "€4.8K"], ["South", "€3.6K"]]
    )
    total = Candidate(query=TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]))

    check = check_figure(
        total,
        [example("november", [9000, 8100, 4800, 3600.5], [table])],
        "regions",
        [("en", "EUR")],
    )

    assert (
        check.advice
        == "This block has one row per value of 'region' (North, South): add group_by: [region]."
    )


def test_chart_categories_are_matched_to_a_date_column_as_displayed() -> None:
    chart = ChartBlock(
        slot="trend",
        categories=["October 2026", "November 2026"],
        series={"revenue": [17100.0, 8400.5]},
    )
    total = Candidate(query=TableQuery(table="sales", aggregations=[REVENUE]))

    check = check_figure(
        total, [example("november", [9000, 8100, 4800, 3600.5], [chart])], "trend", [("en", "EUR")]
    )

    assert check.advice == (
        "This block has one row per value of 'month' (October 2026, November 2026): "
        "add group_by: [month]."
    )


def test_rows_missing_from_or_extra_to_the_block_are_named() -> None:
    by_region = Candidate(
        query=TableQuery(
            table="sales", filters=[LATEST], group_by=["region"], aggregations=[REVENUE]
        )
    )
    north_only = TableBlock(slot="t", columns=["Region", "Revenue"], rows=[["North", "€4.8K"]])
    three = TableBlock(
        slot="t",
        columns=["Region", "Revenue"],
        rows=[["North", "€4.8K"], ["South", "€3.6K"], ["East", "€1K"]],
    )

    extra = check_figure(
        by_region, [example("n", [9000, 8100, 4800, 3600.5], [north_only])], "t", [("en", "EUR")]
    )
    missing = check_figure(
        by_region, [example("n", [9000, 8100, 4800, 3600.5], [three])], "t", [("en", "EUR")]
    )

    assert (
        extra.advice
        == "Your result has 2 rows, the block 1: South not in the block, filter them out."
    )
    assert missing.advice == "Your result has 2 rows, the block 3: the block also shows East."


def test_a_right_shape_gets_no_advice() -> None:
    november = example("november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€99K")])
    total = Candidate(query=TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]))

    assert check_figure(total, [november], "kpi", [("en", "EUR")]).advice == ""


def test_a_margin_is_an_expression_over_two_queries() -> None:
    november = example("november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="m", text="100.0%")])
    margin = Candidate(
        formula=InlineExpression(
            expression="(revenue - cost) / revenue",
            figures={
                "revenue": TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]),
                "cost": TableQuery(
                    table="sales",
                    filters=[LATEST, Filter(column="revenue", op="lt", value=0)],
                    aggregations=[REVENUE],
                ),
            },
        )
    )

    assert check_figure(margin, [november], "m", [("en", "EUR")]).ok


@pytest.mark.parametrize(
    ("expression", "figures", "message"),
    [
        ("a / b", {"a"}, r"missing: \['b'\]"),
        ("a", {"a", "b"}, r"unused: \['b'\]"),
        ("Revenue", {"Revenue"}, "lowercase identifiers"),
    ],
)
def test_expression_names_must_match_their_queries(
    expression: str, figures: set[str], message: str
) -> None:
    query = TableQuery(table="sales", aggregations=[REVENUE])
    with pytest.raises(ValueError, match=message):
        InlineExpression(expression=expression, figures=dict.fromkeys(figures, query))


def test_fixed_dates_are_pointed_to_relative_selectors() -> None:
    examples = [
        example("november", [9000, 8100, 4800, 3600.5], [TextBlock(slot="kpi", text="€8.4K")]),
        example(
            "december",
            [4800, 3600.5, 8600, 4600],
            [TextBlock(slot="kpi", text="€13.2K")],
            ("2026-11-01", "2026-12-01"),
        ),
    ]
    fixed = Candidate(
        query=TableQuery(
            table="sales",
            filters=[Filter(column="month", op="in", value=["2026-11-01", "@previous"])],
            aggregations=[REVENUE],
        )
    )

    check = check_figure(fixed, examples, "kpi", [("en", "EUR")])

    assert check.advice == (
        "Fixed dates (2026-11-01) only fit one example: use '@latest', '@previous' or "
        "'@latest-N', also inside an 'in' list."
    )
