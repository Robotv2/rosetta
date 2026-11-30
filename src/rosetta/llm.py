from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from rosetta.config import Settings

_EXTRAS = {"anthropic", "openai", "ollama"}


class ModelError(ValueError):
    pass


def chat_model(settings: Settings, model: str | None = None) -> BaseChatModel:
    """The only place where a chat model is created; the provider comes from the model string."""
    name = model or settings.model
    provider = name.split(":", 1)[0] if ":" in name else ""
    options: dict[str, Any] = {}
    if settings.temperature is not None:
        options["temperature"] = settings.temperature
    try:
        chat = init_chat_model(name, **options)
    except ImportError as error:
        install = (
            f"uv sync --extra {provider}" if provider in _EXTRAS else f"uv add langchain-{provider}"
        )
        raise ModelError(f"Model '{name}' needs its provider package: run `{install}`") from error
    except ValueError as error:
        raise ModelError(f"Cannot use model '{name}': {error}") from error
    if not isinstance(chat, BaseChatModel):
        raise ModelError(f"Model '{name}' did not resolve to a chat model")
    return chat
