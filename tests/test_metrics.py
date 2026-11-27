from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from rosetta.contracts import bind_inputs
from rosetta.metrics import evaluate_metrics
from rosetta.query import QueryError
from rosetta.sources import load_inputs
from rosetta.spec import TransformationSpec


def test_metrics_are_computed_on_bound_tables(
    spec_payload: dict[str, Any], monthly_workbook: Path, memo_docx: Path, chart_png: Path
) -> None:
    spec = TransformationSpec.model_validate(spec_payload)
    bound = bind_inputs(spec.inputs, load_inputs([monthly_workbook, memo_docx, chart_png]))

    results = evaluate_metrics(spec.metrics, bound.tables)

    assert list(results) == ["revenue_by_region", "latest_month"]
    assert results["revenue_by_region"].to_dict(orient="records") == [
        {"region": "North", "total": 255_500},
        {"region": "South", "total": 98_250},
    ]
    assert results["latest_month"].loc[0, "month_max"] == pd.Timestamp("2026-11-01")


def test_failing_metric_is_named(spec_payload: dict[str, Any], sales_csv: Path) -> None:
    spec_payload["inputs"] = [{"role": "revenue", "kind": "table", "file_pattern": "*.csv"}]
    spec_payload["output"]["sections"][0]["inputs"] = []
    spec = TransformationSpec.model_validate(spec_payload)
    bound = bind_inputs(spec.inputs, load_inputs([sales_csv]))

    with pytest.raises(QueryError, match=r"Metric 'latest_month': Unknown column\(s\) \['month'\]"):
        evaluate_metrics(spec.metrics, bound.tables)
