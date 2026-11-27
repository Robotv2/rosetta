from typing import Any

import pytest
from pydantic import ValidationError

from rosetta.spec import DocumentInput, ImageInput, TableInput, TransformationSpec


def test_valid_spec_parses_each_input_kind(spec_payload: dict[str, Any]) -> None:
    spec = TransformationSpec.model_validate(spec_payload)

    assert [type(contract) for contract in spec.inputs] == [TableInput, DocumentInput, ImageInput]
    assert spec.spec_version == 1
    assert spec.metrics[0].query.table == "revenue"


def test_kind_specific_fields_are_rejected_elsewhere(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"][1]["sheet"] = "Sheet1"

    with pytest.raises(ValidationError, match="sheet"):
        TransformationSpec.model_validate(spec_payload)


def test_roles_must_be_identifiers(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"][1]["role"] = "Board memo"

    with pytest.raises(ValidationError, match="role"):
        TransformationSpec.model_validate(spec_payload)


def test_unknown_spec_version_is_rejected(spec_payload: dict[str, Any]) -> None:
    spec_payload["spec_version"] = 2

    with pytest.raises(ValidationError, match="spec_version"):
        TransformationSpec.model_validate(spec_payload)


def test_every_reference_problem_is_reported(spec_payload: dict[str, Any]) -> None:
    spec_payload["inputs"].append({"role": "memo", "kind": "document", "file_pattern": "x.pdf"})
    spec_payload["metrics"].append(dict(spec_payload["metrics"][1]))
    spec_payload["metrics"].append({"name": "orders", "query": {"table": "orders"}})
    spec_payload["metrics"].append({"name": "from_memo", "query": {"table": "memo"}})
    spec_payload["output"]["sections"][0]["metrics"].append("margin")
    spec_payload["output"]["sections"][0]["inputs"] += ["appendix", "revenue"]

    with pytest.raises(ValidationError) as error:
        TransformationSpec.model_validate(spec_payload)

    message = str(error.value)
    assert "Duplicate input role 'memo'" in message
    assert "Duplicate metric name 'latest_month'" in message
    assert "Metric 'orders' reads unknown input 'orders'" in message
    assert "Metric 'from_memo' reads 'memo', a document; metrics can only read tables" in message
    assert "Section 'Overview' uses unknown metric 'margin'" in message
    assert "Section 'Overview' uses unknown input 'appendix'" in message
    assert "Section 'Overview' lists table 'revenue' as context" in message


def test_output_needs_at_least_one_section(spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["sections"] = []

    with pytest.raises(ValidationError, match="sections"):
        TransformationSpec.model_validate(spec_payload)
