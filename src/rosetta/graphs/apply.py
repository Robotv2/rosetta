import operator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, TypedDict

import pandas as pd
from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from rosetta.assemble import build_document
from rosetta.contracts import BoundInputs
from rosetta.graphs.writing import build_writing_graph, initial_state
from rosetta.metrics import evaluate_metrics
from rosetta.output import OutputDocument
from rosetta.prompts import context_texts, writing_messages
from rosetta.renderers import render
from rosetta.spec import TextSlot, TransformationSpec


def _merge(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    return {**left, **right}


class ApplyState(TypedDict, total=False):
    spec: TransformationSpec
    bound: BoundInputs
    output_path: Path
    output_format: str
    template: Path | None
    results: dict[str, pd.DataFrame]
    texts: Annotated[dict[str, str], _merge]
    issues: Annotated[list[tuple[str, str]], operator.add]
    document: OutputDocument


class WriteTask(TypedDict):
    slot: TextSlot
    spec: TransformationSpec
    results: dict[str, pd.DataFrame]
    bound: BoundInputs


@dataclass(frozen=True)
class ApplyResult:
    document: OutputDocument
    issues: list[str]


def build_apply_graph(model: BaseChatModel) -> CompiledStateGraph[Any, Any, Any, Any]:
    """compute -> one write per text slot, in parallel -> assemble -> render."""
    writer = build_writing_graph(model)

    def compute(state: ApplyState) -> dict[str, Any]:
        return {"results": evaluate_metrics(state["spec"].metrics, state["bound"].tables)}

    def dispatch(state: ApplyState) -> list[Send] | str:
        tasks = [
            Send(
                "write",
                WriteTask(
                    slot=slot,
                    spec=state["spec"],
                    results=state["results"],
                    bound=state["bound"],
                ),
            )
            for slot in state["spec"].output.slots
            if isinstance(slot, TextSlot)
        ]
        return tasks or "assemble"

    def write(state: WriteTask) -> dict[str, Any]:
        slot, spec = state["slot"], state["spec"]
        outcome = writer.invoke(
            initial_state(
                writing_messages(slot, spec, state["results"], state["bound"]),
                context_texts(slot, spec, state["results"], state["bound"]),
                spec.output.language,
                slot.max_chars,
                slot.metrics,
            )
        )
        issues = [(slot.id, problem) for problem in outcome["problems"]]
        return {"texts": {slot.id: outcome["text"]}, "issues": issues}

    def assemble(state: ApplyState) -> dict[str, Any]:
        texts = state.get("texts", {})
        return {"document": build_document(state["spec"], state["bound"], state["results"], texts)}

    def write_file(state: ApplyState) -> dict[str, Any]:
        render(
            state["document"], state["output_format"], state["output_path"], state.get("template")
        )
        return {}

    graph = StateGraph(ApplyState)
    graph.add_node("compute", compute)
    graph.add_node("write", write, input_schema=WriteTask)
    graph.add_node("assemble", assemble)
    graph.add_node("render", write_file)
    graph.add_edge(START, "compute")
    graph.add_conditional_edges("compute", dispatch, ["write", "assemble"])
    graph.add_edge("write", "assemble")
    graph.add_edge("assemble", "render")
    graph.add_edge("render", END)
    return graph.compile()


def apply_spec(
    model: BaseChatModel,
    spec: TransformationSpec,
    bound: BoundInputs,
    output_path: Path,
    output_format: str,
    template: Path | None = None,
) -> ApplyResult:
    final = build_apply_graph(model).invoke(
        {
            "spec": spec,
            "bound": bound,
            "output_path": output_path,
            "output_format": output_format,
            "template": template,
            "texts": {},
            "issues": [],
        }
    )
    order = {slot.id: index for index, slot in enumerate(spec.output.slots)}
    issues = sorted(final["issues"], key=lambda issue: order[issue[0]])
    return ApplyResult(
        document=final["document"],
        issues=[f"Slot '{slot}': {problem}" for slot, problem in issues],
    )
