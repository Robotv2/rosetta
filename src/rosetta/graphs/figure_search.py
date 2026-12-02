from collections.abc import Sequence
from contextlib import suppress
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.errors import GraphRecursionError

from rosetta.examples import Example
from rosetta.figures import Candidate, InlineExpression, Locale, check_figure, describe_block
from rosetta.query import TableQuery
from rosetta.search import Found
from rosetta.tools import build_table_tools, explain_validation_error

MAX_STEPS = 40

SEARCH_PROMPT = """You find how a number shown in a finished document was computed from tables.

Explore the tables with the tools, form a hypothesis, then check it: check_figure takes the same
arguments as query_table; check_expression computes arithmetic over several such queries, for a
change, a share, a rate or a margin. Both compute the figure on every example and say whether it
reads exactly like the document in each one. Adjust and try again until one reports a match.

- The same computation must work on every example, and on future files: pick periods with the
  relative selectors '@latest', '@previous' or '@latest-N', never with a fixed date.
- Figures are often totals, averages or counts, filtered on a period or a category, grouped by
  a column for tables and charts, the change between two periods, or a combination such as
  (revenue - cost) / revenue.
- To filter or aggregate figures that are already grouped, such as customers with two orders or
  more or the average of regional totals, give the query a 'source': another query whose result
  it reads instead of a table.
- When a check reports a match, stop and reply DONE."""


def search_figure(
    model: BaseChatModel, examples: Sequence[Example], slot: str, locales: Sequence[Locale]
) -> Found | None:
    """Let the model search a figure for one block; only a candidate the code checked is kept."""
    accepted: list[Found] = []

    # A model may compute the right figure with query_table and stop there: check it anyway.
    def check_query_result(query: TableQuery) -> str:
        result = check_figure(Candidate(query=query), examples, slot, locales)
        if not result.ok:
            return ""
        accepted.append(Found(Candidate(query=query), result.fits))
        return f"This result matches block '{slot}' on every example: it is accepted. Reply DONE."

    tools = [
        *build_table_tools(examples[0].bound.tables, check_query_result),
        *_check_tools(examples, slot, locales, accepted),
    ]
    agent = create_agent(model, tools, system_prompt=SEARCH_PROMPT)
    # Running out of steps simply means nothing was found.
    with suppress(GraphRecursionError):
        agent.invoke(
            {"messages": [HumanMessage(task(examples, slot))]},
            {"recursion_limit": MAX_STEPS},
        )
    return accepted[0] if accepted else None


def task(examples: Sequence[Example], slot: str) -> str:
    first = examples[0]
    shown = [
        f"- {example.name}: {describe_block(example.reference.block(slot))}" for example in examples
    ]
    layout = [f"- {block.slot}: {describe_block(block)}" for block in first.reference.blocks()]
    return "\n".join(
        [
            f"Find the figure shown in block '{slot}'. It reads:",
            *shown,
            "",
            f"The tools read the tables of example '{first.name}'. Its document contains:",
            *layout,
        ]
    )


def _check_tools(
    examples: Sequence[Example], slot: str, locales: Sequence[Locale], accepted: list[Found]
) -> list[BaseTool]:
    # Small models fill flat arguments far more reliably than a query nested in another object.
    def check(candidate: Candidate) -> str:
        result = check_figure(candidate, examples, slot, locales)
        if result.ok:
            accepted.append(Found(candidate, result.fits))
        return result.report()

    @tool("check_figure", args_schema=TableQuery)
    def check_query(**fields: Any) -> str:
        """Compute a query on every example and compare the result with the block in each document.

        Takes the same arguments as query_table.
        """
        return check(Candidate(query=TableQuery.model_validate(fields)))

    @tool("check_expression", args_schema=InlineExpression)
    def check_expression(**fields: Any) -> str:
        """Compute an expression on every example and compare it with the block in each document.

        'expression' is arithmetic (+ - * / and parentheses) over names; 'figures' gives, for
        each name, a query with the same arguments as query_table. A change between periods is
        '(latest - previous) / previous', a margin '(revenue - cost) / revenue'.
        """
        return check(Candidate(formula=InlineExpression.model_validate(fields)))

    tools: list[BaseTool] = [check_query, check_expression]
    for check_tool in tools:
        check_tool.handle_tool_error = True
        check_tool.handle_validation_error = explain_validation_error
    return tools
