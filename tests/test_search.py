import time

from sales_examples import example

from rosetta.figures import locales_for
from rosetta.output import ChartBlock, TableBlock, TextBlock, ValueBlock
from rosetta.query import Filter
from rosetta.search import find_obvious, obvious_candidates

NOVEMBER = [9000, 8100, 4800, 3600.5]
DECEMBER = [4800, 3600.5, 8600, 4600]


def reference(
    revenue: str, change: str, regions: list[list[str]], trend: list[float], months: list[str]
) -> list:
    return [
        TextBlock(slot="title", text="Sales review"),
        TextBlock(slot="kpi", text=revenue),
        ValueBlock(slot="change", text=change, label="vs previous month"),
        TableBlock(slot="regions", columns=["Region", "Revenue"], rows=regions),
        ChartBlock(slot="trend", categories=months, series={"revenue": trend}),
    ]


def test_obvious_figures_are_found_on_every_example() -> None:
    examples = [
        example(
            "november",
            NOVEMBER,
            reference(
                "€8.4K",
                "-50.9%",
                [["North", "€4.8K"], ["South", "€3.6K"]],
                [17100.0, 8400.5],
                ["October 2026", "November 2026"],
            ),
        ),
        example(
            "december",
            DECEMBER,
            reference(
                "€13.2K",
                "+57.1%",
                [["North", "€8.6K"], ["South", "€4.6K"]],
                [8400.5, 13200.0],
                ["November 2026", "December 2026"],
            ),
            ("2026-11-01", "2026-12-01"),
        ),
    ]
    slots = ["title", "kpi", "change", "regions", "trend"]

    started = time.perf_counter()
    found = find_obvious(examples, slots, locales_for(e.reference for e in examples))
    elapsed = time.perf_counter() - started

    assert set(found) == {"kpi", "change", "regions", "trend"}
    kpi = found["kpi"].candidate.query
    assert kpi is not None
    assert kpi.filters == [Filter(column="month", op="eq", value="@latest")]
    assert [(a.column, a.function) for a in kpi.aggregations] == [("revenue", "sum")]
    assert found["kpi"].fits[("en", "EUR")] == (frozenset({"compact_currency"}),)
    change = found["change"].candidate.formula
    assert change is not None and change.expression == "(latest - previous) / previous"
    regions = found["regions"].candidate.query
    assert regions is not None
    assert (regions.group_by, regions.sort_by, regions.descending) == (["region"], [], False)
    trend = found["trend"].candidate.query
    assert trend is not None and trend.group_by == ["month"] and trend.filters == []
    assert elapsed < 5


def test_sorting_is_tried_when_the_reference_order_needs_it() -> None:
    table = TableBlock(
        slot="regions", columns=["Region", "Revenue"], rows=[["South", "€8.1K"], ["North", "€9K"]]
    )
    examples = [example("november", NOVEMBER, [table])]

    found = find_obvious(examples, ["regions"], [("en", "EUR")])

    query = found["regions"].candidate.query
    assert query is not None
    assert (query.group_by, query.sort_by, query.descending) == (["region"], ["revenue"], False)


def test_text_dates_count_as_periods() -> None:
    november = example("november", NOVEMBER, [])
    frame = november.bound.tables.get("sales").frame
    frame["month"] = frame["month"].dt.strftime("%Y-%m-%d")

    filters = {
        tuple((f.column, f.value) for f in candidate.query.filters)
        for candidate in obvious_candidates(november.bound.tables)
        if candidate.query is not None
    }

    assert (("month", "@latest"),) in filters
