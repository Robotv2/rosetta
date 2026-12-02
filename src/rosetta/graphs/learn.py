import operator
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send
from pydantic import ValidationError

from rosetta.classify import Layout, TextDraft, classify, looks_like_figure
from rosetta.contracts import bind_inputs
from rosetta.describe import describe_text
from rosetta.examples import Example, LearnError, draft_contracts
from rosetta.figures import Locale, locales_for
from rosetta.graphs.figure_search import search_figure
from rosetta.outlines import read_outline
from rosetta.output import OutputDocument
from rosetta.score import Score, score_spec
from rosetta.search import Found, find_obvious
from rosetta.sources import load_inputs
from rosetta.spec import (
    InputContract,
    OutputFormat,
    OutputSpec,
    PageSpec,
    Slot,
    TextSlot,
    TransformationSpec,
)

FORMATS_BY_SUFFIX: dict[str, OutputFormat] = {".md": "markdown", ".pptx": "pptx"}


@dataclass(frozen=True)
class Pair:
    """Input files and the document that was made from them."""

    inputs: Path
    reference: Path


@dataclass(frozen=True)
class LearnResult:
    spec: TransformationSpec
    score: Score
    searched: list[str]
    notes: list[str]


def _merge(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    return {**left, **right}


class LearnState(TypedDict, total=False):
    pairs: list[Pair]
    template: str | None
    output_format: OutputFormat
    examples: list[Example]
    contracts: list[InputContract]
    locales: list[Locale]
    found: Annotated[dict[str, Found], _merge]
    searched: Annotated[list[str], operator.add]
    layout: Layout
    texts: Annotated[dict[str, TextSlot], _merge]
    notes: Annotated[list[str], operator.add]
    spec: TransformationSpec
    score: Score


class SearchTask(TypedDict):
    slot: str
    examples: list[Example]
    locales: list[Locale]


class DescribeTask(TypedDict):
    draft: TextDraft
    examples: list[Example]
    layout: Layout


def build_learn_graph(model: BaseChatModel) -> CompiledStateGraph[Any, Any, Any, Any]:
    """read -> obvious figures -> searches in parallel -> classify -> descriptions -> spec."""

    def read(state: LearnState) -> dict[str, Any]:
        pairs = state["pairs"]
        suffixes = {pair.reference.suffix.lower() for pair in pairs}
        if len(suffixes) > 1:
            raise LearnError(f"The references must share one format, got {sorted(suffixes)}")
        [suffix] = suffixes
        if suffix not in FORMATS_BY_SUFFIX:
            raise LearnError(f"Cannot learn from {suffix} references yet")
        inputs = [load_inputs([pair.inputs]) for pair in pairs]
        contracts = draft_contracts(inputs)
        examples = [
            Example(_name(pair), bind_inputs(contracts, found), read_outline(pair.reference))
            for pair, found in zip(pairs, inputs, strict=True)
        ]
        locales = locales_for(example.reference for example in examples)
        return {
            "examples": examples,
            "contracts": contracts,
            "locales": locales,
            "output_format": FORMATS_BY_SUFFIX[suffix],
        }

    def obvious(state: LearnState) -> dict[str, Any]:
        slots = _figure_slots(state["examples"][0].reference)
        return {"found": find_obvious(state["examples"], slots, state["locales"])}

    def dispatch_searches(state: LearnState) -> list[Send] | str:
        found = state.get("found", {})
        tasks = [
            Send(
                "search",
                SearchTask(slot=slot, examples=state["examples"], locales=state["locales"]),
            )
            for slot in _figure_slots(state["examples"][0].reference)
            if slot not in found
        ]
        return tasks or "classify"

    def search(state: SearchTask) -> dict[str, Any]:
        figure = search_figure(model, state["examples"], state["slot"], state["locales"])
        if figure is None:
            return {}
        return {"found": {state["slot"]: figure}, "searched": [state["slot"]]}

    def classify_blocks(state: LearnState) -> dict[str, Any]:
        return {"layout": classify(state["examples"], state.get("found", {}))}

    def dispatch_descriptions(state: LearnState) -> list[Send] | str:
        tasks = [
            Send(
                "describe",
                DescribeTask(draft=draft, examples=state["examples"], layout=state["layout"]),
            )
            for page in state["layout"].pages
            for draft in page.slots
            if isinstance(draft, TextDraft)
        ]
        return tasks or "assemble"

    def describe(state: DescribeTask) -> dict[str, Any]:
        described = describe_text(model, state["draft"], state["examples"], state["layout"])
        return {"texts": {described.slot.id: described.slot}, "notes": described.problems}

    def assemble(state: LearnState) -> dict[str, Any]:
        spec = assemble_spec(
            state["examples"],
            state["contracts"],
            state["layout"],
            state.get("texts", {}),
            state["output_format"],
            state.get("template"),
        )
        return {"spec": spec}

    def score(state: LearnState) -> dict[str, Any]:
        return {"score": score_spec(state["spec"], state["examples"])}

    graph = StateGraph(LearnState)
    graph.add_node("read", read)
    graph.add_node("obvious", obvious)
    graph.add_node("search", search, input_schema=SearchTask)
    graph.add_node("classify", classify_blocks)
    graph.add_node("describe", describe, input_schema=DescribeTask)
    graph.add_node("assemble", assemble)
    graph.add_node("score", score)
    graph.add_edge(START, "read")
    graph.add_edge("read", "obvious")
    graph.add_conditional_edges("obvious", dispatch_searches, ["search", "classify"])
    graph.add_edge("search", "classify")
    graph.add_conditional_edges("classify", dispatch_descriptions, ["describe", "assemble"])
    graph.add_edge("describe", "assemble")
    graph.add_edge("assemble", "score")
    graph.add_edge("score", END)
    return graph.compile()


def learn_spec(
    model: BaseChatModel, pairs: Sequence[Pair], template: str | None = None
) -> LearnResult:
    """Learn a spec from example pairs; template is where the spec will find a reference deck."""
    if not pairs:
        raise LearnError("Learning needs at least one example")
    final = build_learn_graph(model).invoke(
        {
            "pairs": list(pairs),
            "template": template,
            "found": {},
            "searched": [],
            "texts": {},
            "notes": [],
        }
    )
    return LearnResult(
        spec=final["spec"],
        score=final["score"],
        searched=sorted(final["searched"]),
        notes=[*final["layout"].notes, *final["notes"]],
    )


def assemble_spec(
    examples: Sequence[Example],
    contracts: list[InputContract],
    layout: Layout,
    texts: dict[str, TextSlot],
    output_format: OutputFormat,
    template: str | None,
) -> TransformationSpec:
    reference = examples[0].reference
    pages = []
    for page in layout.pages:
        slots: list[Slot] = [
            texts[draft.slot] if isinstance(draft, TextDraft) else draft for draft in page.slots
        ]
        if slots:
            pages.append(PageSpec(title=page.title, slots=slots))
    if not pages:
        raise LearnError("Nothing in the references could be learned")
    try:
        return TransformationSpec(
            name=reference.title,
            inputs=contracts,
            metrics=layout.metrics,
            output=OutputSpec(
                format=output_format,
                template=template if output_format == "pptx" else None,
                language=layout.language,
                currency=layout.currency,
                pages=pages,
            ),
        )
    except ValidationError as error:
        raise LearnError(f"The learned spec is not valid:\n{error}") from error


def _name(pair: Pair) -> str:
    return pair.inputs.stem if pair.inputs.is_dir() else pair.reference.stem


def _figure_slots(reference: OutputDocument) -> list[str]:
    return [block.slot for block in reference.blocks() if looks_like_figure(block)]
