from pathlib import Path

from fakes import call
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage

from rosetta.graphs.figure_search import SEARCH_PROMPT
from rosetta.graphs.learn import Pair

MONTHS = {"november": ("2026-10-01", "2026-11-01"), "december": ("2026-11-01", "2026-12-01")}
REVENUE = {"november": (9000, 8100, 4800, 3600.5), "december": (4800, 3600.5, 8600, 4600)}
SHOWN = {
    "november": ("€8.4K", "€13.8K", "Revenue fell to €8.4K, the North ahead.", ("€4.8K", "€3.6K")),
    "december": (
        "€13.2K",
        "€13.4K",
        "Revenue rose to €13.2K on a new contract.",
        ("€8.6K", "€4.6K"),
    ),
}
NORTH_TO_DATE = {
    "table": "sales",
    "filters": [{"column": "region", "op": "eq", "value": "North"}],
    "aggregations": [{"column": "revenue", "function": "sum"}],
}
DESCRIPTION = {"instructions": "Comment on the latest month revenue in one sentence.", "inputs": []}


def make_pair(root: Path, name: str) -> Pair:
    """A sales export and the Markdown review written from it, for one month."""
    folder = root / name
    folder.mkdir()
    first, second = MONTHS[name]
    north_old, south_old, north, south = REVENUE[name]
    (folder / f"sales_{second[:7].replace('-', '_')}.csv").write_text(
        "month,region,revenue\n"
        f"{first},North,{north_old}\n{first},South,{south_old}\n"
        f"{second},North,{north}\n{second},South,{south}\n",
        encoding="utf-8",
    )
    latest, north_to_date, comment, (north_shown, south_shown) = SHOWN[name]
    reference = root / f"{name}.md"
    reference.write_text(
        "# Sales review\n\n"
        f"- **Latest month revenue**: {latest}\n"
        f"- **North revenue to date**: {north_to_date}\n\n"
        f"{comment}\n\n"
        "| region | revenue |\n| --- | --- |\n"
        f"| North | {north_shown} |\n| South | {south_shown} |\n",
        encoding="utf-8",
    )
    return Pair(folder, reference)


def respond(messages: list[BaseMessage]) -> AIMessage:
    """Find 'North revenue to date' when searching, describe the comment otherwise."""
    searching = isinstance(messages[0], SystemMessage) and messages[0].text == SEARCH_PROMPT
    if not searching:
        return call("TextDescription", 1, **DESCRIPTION)
    if isinstance(messages[-1], ToolMessage):
        return AIMessage("DONE")
    return call("query_table", 1, **NORTH_TO_DATE)
