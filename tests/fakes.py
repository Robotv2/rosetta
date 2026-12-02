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


class ToolCallingChatModel(BaseChatModel):
    """Chat model double for agents: each turn returns a scripted message, tool calls included."""

    respond: Callable[[list[BaseMessage]], AIMessage]
    calls: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "tool-calling-scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ToolCallingChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.respond(messages))])


def turns(*messages: AIMessage) -> Callable[[list[BaseMessage]], AIMessage]:
    """Reply with the given messages in order, repeating the last one."""
    remaining = list(messages)

    def respond(history: list[BaseMessage]) -> AIMessage:
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    return respond


def call(name: str, number: int = 1, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{number}"}])
