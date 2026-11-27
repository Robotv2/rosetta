import pytest

from rosetta.config import Settings


def test_settings_read_prefixed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ROSETTA_MODEL", "openai:gpt-4o-mini")
    monkeypatch.setenv("ROSETTA_MAX_REFINEMENTS", "5")

    settings = Settings(_env_file=None)

    assert settings.model == "openai:gpt-4o-mini"
    assert settings.max_refinements == 5


def test_negative_refinements_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ROSETTA_MAX_REFINEMENTS", "-1")

    with pytest.raises(ValueError):
        Settings(_env_file=None)
