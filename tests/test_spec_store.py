from pathlib import Path
from typing import Any

import pytest
import yaml

from rosetta.spec import SpecError, TransformationSpec, load_spec, save_spec


def test_spec_survives_a_yaml_round_trip(tmp_path: Path, spec_payload: dict[str, Any]) -> None:
    spec = TransformationSpec.model_validate(spec_payload)
    path = tmp_path / "spec.yaml"

    save_spec(spec, path)

    assert load_spec(path) == spec


def test_saved_yaml_is_compact_and_readable(tmp_path: Path, spec_payload: dict[str, Any]) -> None:
    spec_payload["output"]["language"] = "fr"
    spec_payload["output"]["sections"][0]["title"] = "Synthèse"
    path = tmp_path / "spec.yaml"

    save_spec(TransformationSpec.model_validate(spec_payload), path)

    text = path.read_text(encoding="utf-8")
    assert text.startswith("spec_version: 1\nname: Business review\n")
    assert "title: Synthèse" in text
    assert "descending: true" in text
    assert "filters" not in text
    assert yaml.safe_load(text)["inputs"][1] == {
        "role": "memo",
        "file_pattern": "memo*.docx",
        "kind": "document",
    }


def test_invalid_yaml_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "spec.yaml"
    path.write_text("name: [unclosed", encoding="utf-8")

    with pytest.raises(SpecError, match=r"spec\.yaml is not valid YAML"):
        load_spec(path)


def test_yaml_must_be_a_mapping(tmp_path: Path) -> None:
    path = tmp_path / "spec.yaml"
    path.write_text("- just\n- a list\n", encoding="utf-8")

    with pytest.raises(SpecError, match="must contain a YAML mapping"):
        load_spec(path)


def test_validation_errors_are_listed_one_per_line(
    tmp_path: Path, spec_payload: dict[str, Any]
) -> None:
    spec_payload["inputs"][1]["role"] = "Board memo"
    spec_payload["metrics"][0]["query"]["table"] = "orders"
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(spec_payload), encoding="utf-8")

    with pytest.raises(SpecError) as error:
        load_spec(path)

    lines = str(error.value).splitlines()
    assert lines[0] == "spec.yaml is not a valid spec:"
    assert lines[1].startswith("- inputs.1.document.role: String should match pattern")

    spec_payload["inputs"][1]["role"] = "memo"
    path.write_text(yaml.safe_dump(spec_payload), encoding="utf-8")

    with pytest.raises(SpecError) as error:
        load_spec(path)

    assert str(error.value).splitlines()[1:] == [
        "- Metric 'revenue_by_region' reads unknown input 'orders'"
    ]
