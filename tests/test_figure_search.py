from fakes import ToolCallingChatModel, call, turns
from langchain_core.messages import AIMessage, ToolMessage
from sales_examples import example

from rosetta.graphs.figure_search import search_figure, task
from rosetta.output import TextBlock, ValueBlock

NOVEMBER = [9000, 8100, 4800, 3600.5]
DECEMBER = [4800, 3600.5, 8600, 4600]
DECEMBER_MONTHS = ("2026-11-01", "2026-12-01")

LATEST_SUM = {
    "table": "sales",
    "filters": [{"column": "month", "op": "eq", "value": "@latest"}],
    "aggregations": [{"column": "revenue", "function": "sum"}],
}
FIXED_DATE_SUM = {
    "table": "sales",
    "filters": [{"column": "month", "op": "eq", "value": "2026-11-01"}],
    "aggregations": [{"column": "revenue", "function": "sum"}],
}


def examples() -> list:
    return [
        example(
            "november",
            NOVEMBER,
            [
                TextBlock(slot="label", text="Latest month revenue"),
                TextBlock(slot="kpi", text="€8.4K"),
            ],
        ),
        example(
            "december",
            DECEMBER,
            [
                TextBlock(slot="label", text="Latest month revenue"),
                TextBlock(slot="kpi", text="€13.2K"),
            ],
            DECEMBER_MONTHS,
        ),
    ]


def tool_replies(model: ToolCallingChatModel) -> list[str]:
    return [m.text for m in model.calls[-1] if isinstance(m, ToolMessage)]


def test_the_agent_explores_then_keeps_the_figure_the_code_accepted() -> None:
    model = ToolCallingChatModel(
        respond=turns(
            call("describe_table", 1, table="sales"),
            call("check_figure", 2, **FIXED_DATE_SUM),
            call("check_figure", 3, **LATEST_SUM),
            AIMessage("DONE"),
        )
    )

    found = search_figure(model, examples(), "kpi", [("en", "EUR")])

    assert found is not None
    assert found.candidate.query is not None
    assert found.candidate.query.filters[0].value == "@latest"
    replies = tool_replies(model)
    assert '"name":"revenue"' in replies[0]
    assert replies[1].endswith("NO MATCH.")
    assert "december: computed 8400.5;" in replies[1]
    assert replies[2].endswith("MATCH on every example.")


def test_nothing_is_kept_when_no_candidate_matched() -> None:
    model = ToolCallingChatModel(
        respond=turns(call("check_figure", 1, **FIXED_DATE_SUM), AIMessage("I could not find it."))
    )

    assert search_figure(model, examples(), "kpi", [("en", "EUR")]) is None


def test_an_endless_search_stops() -> None:
    attempts = iter(range(1000))
    model = ToolCallingChatModel(
        respond=lambda messages: call("check_figure", next(attempts), **FIXED_DATE_SUM)
    )

    assert search_figure(model, examples(), "kpi", [("en", "EUR")]) is None
    assert len(model.calls) <= 25


def test_invalid_proposals_are_explained_to_the_model() -> None:
    model = ToolCallingChatModel(
        respond=turns(
            call("check_figure", 1), call("check_figure", 2, **LATEST_SUM), AIMessage("DONE")
        )
    )

    found = search_figure(model, examples(), "kpi", [("en", "EUR")])

    assert found is not None
    assert tool_replies(model)[0] == (
        "Invalid arguments: Name the table to read in 'table', or give a 'source' query to read "
        "its result instead; not both"
    )


def test_changes_are_checked_as_a_formula_over_two_queries() -> None:
    previous = {**LATEST_SUM, "filters": [{"column": "month", "op": "eq", "value": "@previous"}]}
    items = examples()
    for item, text in zip(items, ["-50.9%", "+57.1%"], strict=True):
        item.reference.pages[0].blocks.append(TextBlock(slot="change", text=text))
    model = ToolCallingChatModel(
        respond=turns(
            call(
                "check_expression",
                1,
                expression="(latest - previous) / previous",
                figures={"latest": LATEST_SUM, "previous": previous},
            ),
            AIMessage("DONE"),
        )
    )

    found = search_figure(model, items, "change", [("en", "EUR")])

    assert found is not None
    assert found.candidate.formula is not None
    assert found.fits == {("en", "EUR"): (frozenset({"percent_signed"}),)}


def test_the_task_shows_the_block_in_every_example_and_the_layout() -> None:
    assert task(examples(), "kpi") == (
        "Find the figure shown in block 'kpi'. It reads:\n"
        "- november: '€8.4K'\n"
        "- december: '€13.2K'\n"
        "\n"
        "The tools read the tables of example 'november'. Its document contains:\n"
        "- label: 'Latest month revenue'\n"
        "- kpi: '€8.4K'"
    )


def test_a_query_result_that_matches_is_accepted_without_a_check() -> None:
    model = ToolCallingChatModel(respond=turns(call("query_table", 1, **LATEST_SUM), AIMessage("")))

    found = search_figure(model, examples(), "kpi", [("en", "EUR")])

    assert found is not None
    assert found.candidate.query is not None
    assert found.candidate.query.filters[0].value == "@latest"
    assert tool_replies(model)[0] == (
        "revenue_sum\n8400.5\n"
        "This result matches block 'kpi' on every example: it is accepted. Reply DONE."
    )


def test_a_query_result_that_does_not_match_gets_no_note() -> None:
    model = ToolCallingChatModel(
        respond=turns(call("query_table", 1, **FIXED_DATE_SUM), AIMessage(""))
    )

    assert search_figure(model, examples(), "kpi", [("en", "EUR")]) is None
    assert tool_replies(model)[0] == "revenue_sum\n8400.5"


def test_the_task_shows_the_label_of_a_value() -> None:
    items = examples()
    for item, text in zip(items, ["€8.4K", "€13.2K"], strict=True):
        item.reference.pages[0].blocks.append(
            ValueBlock(slot="laptop", text=text, label="Laptop revenue, latest month")
        )

    assert task(items, "laptop").splitlines()[:3] == [
        "Find the figure shown in block 'laptop'. It reads:",
        "- november: Laptop revenue, latest month: '€8.4K'",
        "- december: Laptop revenue, latest month: '€13.2K'",
    ]


def test_a_figure_can_be_computed_over_grouped_results() -> None:
    by_region = {
        "table": "sales",
        "filters": [{"column": "month", "op": "eq", "value": "@latest"}],
        "group_by": ["region"],
        "aggregations": [{"column": "revenue", "function": "sum", "alias": "revenue"}],
    }
    items = examples()
    for item, text in zip(items, ["€4.2K", "€6.6K"], strict=True):
        item.reference.pages[0].blocks.append(
            ValueBlock(slot="average", text=text, label="Average revenue per region")
        )
    model = ToolCallingChatModel(
        respond=turns(
            call(
                "check_figure",
                1,
                source=by_region,
                aggregations=[{"column": "revenue", "function": "mean"}],
            ),
            AIMessage("DONE"),
        )
    )

    found = search_figure(model, items, "average", [("en", "EUR")])

    assert found is not None
    assert found.candidate.query is not None
    assert found.candidate.query.source is not None
    assert tool_replies(model)[0].endswith("MATCH on every example.")
