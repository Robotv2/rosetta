from collections.abc import Sequence
from contextlib import suppress
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.errors import GraphRecursionError

from rosetta.examples import Example
from rosetta.figures import Candidate, Locale, check_figure, describe_block
from rosetta.search import Found
from rosetta.tools import build_table_tools, explain_validation_error

MAX_STEPS = 40

SEARCH_PROMPT = """You find how a number shown in a finished document was computed from tables.

Explore the tables with the tools, form a hypothesis, then call check_figure with a query, or
with a formula over two queries. check_figure computes it on every example and says whether it
reads exactly like the document in each one. Adjust and try again until it reports a match.

- The same computation must work on every example, and on future files: pick periods with the
  relative selectors '@latest', '@previous' or '@latest-N', never with a fixed date.
- Figures are often totals, averages or counts, filtered on a period or a category, grouped by
  a column for tables and charts, or the change between two periods.
- When check_figure reports a match, stop and reply DONE."""


def search_figure(
    model: BaseChatModel, examples: Sequence[Example], slot: str, locales: Sequence[Locale]
) -> Found | None:
    """Let the model search a figure for one block; only a candidate the code checked is kept."""
    accepted: list[Found] = []
    tools = [
        *build_table_tools(examples[0].bound.tables),
        _check_tool(examples, slot, locales, accepted),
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


def _check_tool(
    examples: Sequence[Example], slot: str, locales: Sequence[Locale], accepted: list[Found]
) -> BaseTool:
    @tool(args_schema=Candidate)
    def check_figure_tool(**fields: Any) -> str:
        """Compute a figure on every example and compare it with the block in each document.

        Give either 'query', or 'formula' with an operation over two queries.
        """
        candidate = Candidate.model_validate(fields)
        check = check_figure(candidate, examples, slot, locales)
        if check.ok:
            accepted.append(Found(candidate, check.fits))
        return check.report()

    check_figure_tool.name = "check_figure"
    check_figure_tool.handle_validation_error = explain_validation_error
    return check_figure_tool
