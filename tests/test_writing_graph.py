from fakes import ScriptedChatModel, replies
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from rosetta.graphs.writing import build_writing_graph, initial_state

MESSAGES = [SystemMessage("Write in English."), HumanMessage("Figures:\n- revenue: €8.4K")]
CONTEXT = ["- revenue: €8.4K", "- change: -50.9%"]


def write(model: ScriptedChatModel, max_chars: int | None = None) -> dict[str, object]:
    graph = build_writing_graph(model)
    return graph.invoke(initial_state(MESSAGES, CONTEXT, "en", max_chars))


def test_accepted_text_needs_one_call() -> None:
    model = ScriptedChatModel(respond=replies("  Revenue reached €8.4K, down 50.9%.  "))

    state = write(model)

    assert state["text"] == "Revenue reached €8.4K, down 50.9%."
    assert state["problems"] == []
    assert len(model.calls) == 1
    assert model.calls[0] == MESSAGES


def test_invented_number_triggers_one_corrected_retry() -> None:
    model = ScriptedChatModel(respond=replies("Revenue reached €12.3K.", "Revenue reached €8.4K."))

    state = write(model)

    assert state["text"] == "Revenue reached €8.4K."
    assert state["problems"] == []
    second = model.calls[1]
    assert second[:2] == MESSAGES
    assert second[2] == AIMessage("Revenue reached €12.3K.")
    assert isinstance(second[3], HumanMessage)
    assert "These numbers are not in the provided figures: 12.3." in second[3].text
    assert second[3].text.endswith("Rewrite the whole text.")


def test_persistent_problem_is_reported_after_two_attempts() -> None:
    model = ScriptedChatModel(respond=replies("Revenue reached €99.9K."))

    state = write(model)

    assert len(model.calls) == 2
    assert state["text"] == "Revenue reached €99.9K."
    assert state["problems"] == [
        "These numbers are not in the provided figures: 99.9. "
        "Use only the figures you were given, written exactly as provided."
    ]


def test_written_identifier_triggers_a_retry() -> None:
    model = ScriptedChatModel(
        respond=replies("The latest_revenue is €8.4K.", "Revenue reached €8.4K.")
    )

    state = build_writing_graph(model).invoke(
        initial_state(MESSAGES, CONTEXT, "en", None, ["latest_revenue"])
    )

    assert state["text"] == "Revenue reached €8.4K."
    assert "These identifiers must not appear in the text: latest_revenue." in (
        model.calls[1][3].text
    )


def test_length_limit_is_enforced_with_a_retry() -> None:
    model = ScriptedChatModel(respond=replies("Revenue reached €8.4K this month.", "€8.4K."))

    state = write(model, max_chars=10)

    assert state["text"] == "€8.4K."
    assert "The text has 33 characters; the limit is 10." in model.calls[1][3].text
