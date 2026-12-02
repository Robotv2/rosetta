from pathlib import Path
from typing import get_args

import pandas as pd
import pytest

from rosetta.catalog import TableCatalog
from rosetta.contracts import BoundInputs
from rosetta.examples import Example
from rosetta.figures import (
    FORMATS,
    Candidate,
    InlineFormula,
    check_figure,
    locales_for,
)
from rosetta.formatting import ValueFormat
from rosetta.output import ChartBlock, OutputDocument, Page, TableBlock, TextBlock, ValueBlock
from rosetta.query import Aggregation, Filter, TableQuery
from rosetta.readers import Table

LATEST = Filter(column="month", op="eq", value="@latest")
PREVIOUS = Filter(column="month", op="eq", value="@previous")
REVENUE = Aggregation(column="revenue", function="sum", alias="revenue")


def example(
    name: str, revenue: list[float], blocks: list[TextBlock | ValueBlock | TableBlock | ChartBlock]
) -> Example:
    frame = pd.DataFrame(
        {
            "month": pd.to_datetime(["2026-10-01", "2026-10-01", "2026-11-01", "2026-11-01"]),
            "region": ["North", "South", "North", "South"],
            "revenue": revenue,
        }
    )
    tables = TableCatalog([Table(name="sales", source=Path("sales.xlsx"), sheet=None, frame=frame)])
    reference = OutputDocument("Review", "", [Page("", list(blocks))])
    return Example(name, BoundInputs(tables=tables, documents={}, images={}), reference)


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
        formula=InlineFormula(
            op="pct_change",
            value=TableQuery(table="sales", filters=[LATEST], aggregations=[REVENUE]),
            base=TableQuery(table="sales", filters=[PREVIOUS], aggregations=[REVENUE]),
        )
    )

    check = check_figure(change, examples, "change", [("en", "EUR")])

    assert check.fits == {("en", "EUR"): (frozenset({"percent_signed"}),)}
    assert [metric.name for metric in change.metrics("revenue_change")] == [
        "revenue_change_value",
        "revenue_change_base",
        "revenue_change",
    ]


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
