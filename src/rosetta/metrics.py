from collections.abc import Sequence

import pandas as pd

from rosetta.catalog import TableCatalog
from rosetta.query import QueryError, run_query
from rosetta.spec import Metric


def evaluate_metrics(metrics: Sequence[Metric], tables: TableCatalog) -> dict[str, pd.DataFrame]:
    results: dict[str, pd.DataFrame] = {}
    for metric in metrics:
        try:
            results[metric.name] = run_query(tables, metric.query)
        except QueryError as error:
            raise QueryError(f"Metric '{metric.name}': {error}") from error
    return results
