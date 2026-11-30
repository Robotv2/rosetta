from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from rosetta import llm
from rosetta.config import Settings
from rosetta.llm import ModelError, chat_model


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, model="anthropic:some-model", temperature=0.2)


def test_model_comes_from_settings(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    fake = GenericFakeChatModel(messages=iter([AIMessage("hi")]))

    def fake_init(name: str, **kwargs: Any) -> GenericFakeChatModel:
        calls.append((name, kwargs))
        return fake

    monkeypatch.setattr(llm, "init_chat_model", fake_init)

    assert chat_model(settings) is fake
    assert chat_model(settings, model="openai:other") is fake
    assert calls == [
        ("anthropic:some-model", {"temperature": 0.2}),
        ("openai:other", {"temperature": 0.2}),
    ]


@pytest.mark.parametrize(
    ("model", "install"),
    [
        ("anthropic:some-model", "uv sync --extra anthropic"),
        ("groq:llama", "uv add langchain-groq"),
    ],
)
def test_missing_provider_package_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, model: str, install: str
) -> None:
    def missing(name: str, **kwargs: Any) -> None:
        raise ImportError("package not installed")

    monkeypatch.setattr(llm, "init_chat_model", missing)

    with pytest.raises(ModelError, match=f"needs its provider package: run `{install}`"):
        chat_model(settings, model=model)


def test_unknown_model_is_reported(settings: Settings) -> None:
    with pytest.raises(
        ModelError, match="Cannot use model 'mystery': Unable to infer model provider"
    ):
        chat_model(settings, model="mystery")
