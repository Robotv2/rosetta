from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class ScriptedChatModel(BaseChatModel):
    """Chat model double: answers through a function and records every request."""

    respond: Callable[[list[BaseMessage]], str]
    calls: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        reply = AIMessage(content=self.respond(messages))
        return ChatResult(generations=[ChatGeneration(message=reply)])


def replies(*texts: str) -> Callable[[list[BaseMessage]], str]:
    """Respond with the given texts in order, repeating the last one."""
    remaining = list(texts)

    def respond(messages: list[BaseMessage]) -> str:
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    return respond
