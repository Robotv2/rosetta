from collections.abc import Sequence
from typing import Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from rosetta.numbers import check_text

MAX_ATTEMPTS = 2


class SlotState(TypedDict):
    messages: list[BaseMessage]
    context: list[str]
    language: str
    max_chars: int | None
    identifiers: list[str]
    text: str
    problems: list[str]
    attempts: int


def build_writing_graph(model: BaseChatModel) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Draft a text, check it, and redraft once with the problems as feedback."""

    def draft(state: SlotState) -> dict[str, Any]:
        messages = list(state["messages"])
        if state["problems"]:
            feedback = "\n".join(f"- {problem}" for problem in state["problems"])
            messages += [
                AIMessage(state["text"]),
                HumanMessage(f"Your text needs changes:\n{feedback}\nRewrite the whole text."),
            ]
        reply = model.invoke(messages)
        return {"messages": messages, "text": reply.text.strip(), "attempts": state["attempts"] + 1}

    def check(state: SlotState) -> dict[str, Any]:
        problems = check_text(
            state["text"],
            state["context"],
            state["language"],
            state["max_chars"],
            state["identifiers"],
        )
        return {"problems": problems}

    def route(state: SlotState) -> Literal["retry", "done"]:
        return "retry" if state["problems"] and state["attempts"] < MAX_ATTEMPTS else "done"

    graph = StateGraph(SlotState)
    graph.add_node("draft", draft)
    graph.add_node("check", check)
    graph.add_edge(START, "draft")
    graph.add_edge("draft", "check")
    graph.add_conditional_edges("check", route, {"retry": "draft", "done": END})
    return graph.compile()


def initial_state(
    messages: list[BaseMessage],
    context: list[str],
    language: str,
    max_chars: int | None,
    identifiers: Sequence[str] = (),
) -> SlotState:
    return SlotState(
        messages=messages,
        context=context,
        language=language,
        max_chars=max_chars,
        identifiers=list(identifiers),
        text="",
        problems=[],
        attempts=0,
    )
