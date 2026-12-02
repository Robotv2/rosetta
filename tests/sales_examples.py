from pathlib import Path

import pandas as pd

from rosetta.catalog import TableCatalog
from rosetta.contracts import BoundInputs
from rosetta.examples import Example
from rosetta.output import Block, OutputDocument, Page
from rosetta.readers import Table


def example(
    name: str,
    revenue: list[float],
    blocks: list[Block],
    months: tuple[str, str] = ("2026-10-01", "2026-11-01"),
) -> Example:
    frame = pd.DataFrame(
        {
            "month": pd.to_datetime([months[0], months[0], months[1], months[1]]),
            "region": ["North", "South", "North", "South"],
            "revenue": revenue,
        }
    )
    tables = TableCatalog([Table(name="sales", source=Path("sales.xlsx"), sheet=None, frame=frame)])
    reference = OutputDocument("Review", "", [Page("", list(blocks))])
    return Example(name, BoundInputs(tables=tables, documents={}, images={}), reference)
