import math
from collections.abc import Sequence
from typing import Any

import pandas as pd

from rosetta.catalog import TableCatalog
from rosetta.query import QueryError, run_query
from rosetta.spec import Formula, Metric, ordered_metrics


def evaluate_metrics(metrics: Sequence[Metric], tables: TableCatalog) -> dict[str, pd.DataFrame]:
    results: dict[str, pd.DataFrame] = {}
    for metric in ordered_metrics(list(metrics)):
        try:
            if metric.query is not None:
                results[metric.name] = run_query(tables, metric.query)
            else:
                assert metric.formula is not None
                value = _apply(metric.formula, results)
                results[metric.name] = pd.DataFrame({metric.name: [value]})
        except QueryError as error:
            raise QueryError(f"Metric '{metric.name}': {error}") from error
    return {metric.name: results[metric.name] for metric in metrics}


def scalar(frame: pd.DataFrame) -> Any:
    if frame.shape != (1, 1):
        raise QueryError(f"Expected a single value, got {frame.shape[0]}x{frame.shape[1]} cells")
    return frame.iat[0, 0]


def _apply(formula: Formula, results: dict[str, pd.DataFrame]) -> float:
    value = _number(results[formula.value], formula.value)
    base = _number(results[formula.base], formula.base)
    if formula.op == "difference":
        return value - base
    if base == 0:
        return math.nan
    if formula.op == "ratio":
        return value / base
    return (value - base) / base


def _number(frame: pd.DataFrame, name: str) -> float:
    cell = scalar(frame)
    try:
        return float(cell)
    except (TypeError, ValueError) as error:
        raise QueryError(f"'{name}' is not a number ({cell!r})") from error
