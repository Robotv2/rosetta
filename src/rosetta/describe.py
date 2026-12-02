import math
from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from rosetta.classify import Layout, TextDraft
from rosetta.examples import Example
from rosetta.output import TableBlock, TextBlock, ValueBlock
from rosetta.spec import TableSlot, TextSlot, ValueSlot

EXCERPT_CHARS = 600
LENGTH_MARGIN = 1.2

DESCRIBE_PROMPT = """You describe how a text of a document is written, so that it can be written
again from new figures. You get the text as it appears in each example, the figures it cites and
the documents available as context.

Write instructions a writer can follow on new data: what the text covers, in which order, its
tone and its length in sentences. Never copy a figure, a date or a name that belongs to one
example. List the documents the text draws on, if any."""


class TextDescription(BaseModel):
    """How to write a text block again on new data."""

    instructions: str = Field(
        description="What the text says and how, in one to three sentences, with no figure, "
        "date or name taken from the examples."
    )
    inputs: list[str] = Field(
        default_factory=list,
        description="Roles of the documents the text draws on, chosen from the list given.",
    )


def describe_text(
    model: BaseChatModel, draft: TextDraft, examples: Sequence[Example], layout: Layout
) -> TextSlot:
    """Turn a text block into a slot the apply graph can write, with instructions from the model."""
    roles = list(examples[0].bound.documents)
    answer = model.with_structured_output(TextDescription).invoke(
        describe_messages(draft, examples, layout)
    )
    description = TextDescription.model_validate(answer)
    return TextSlot(
        id=draft.slot,
        kind="text",
        instructions=description.instructions.strip(),
        metrics=draft.metrics,
        inputs=[role for role in dict.fromkeys(description.inputs) if role in roles],
        max_chars=max_chars(draft.texts),
        target=draft.target,
    )


def describe_messages(
    draft: TextDraft, examples: Sequence[Example], layout: Layout
) -> list[BaseMessage]:
    sections = [
        "Text in each example:\n"
        + "\n".join(
            f"- {example.name}: {text}" for example, text in zip(examples, draft.texts, strict=True)
        )
    ]
    figures = _figure_lines(draft, examples, layout)
    if figures:
        sections.append("Figures it cites, as shown in each example:\n" + "\n".join(figures))
    documents = [
        f"- {role}: {' '.join(document.text.split())[:EXCERPT_CHARS]}"
        for role, document in examples[0].bound.documents.items()
    ]
    if documents:
        sections.append(f"Documents of example '{examples[0].name}':\n" + "\n".join(documents))
    return [SystemMessage(content=DESCRIBE_PROMPT), HumanMessage(content="\n\n".join(sections))]


def max_chars(texts: Sequence[str]) -> int:
    """Leave some room above the longest example, rounded up to ten characters."""
    return math.ceil(max(len(text) for text in texts) * LENGTH_MARGIN / 10) * 10


def _figure_lines(draft: TextDraft, examples: Sequence[Example], layout: Layout) -> list[str]:
    shown = {
        slot.metric: slot.id
        for page in layout.pages
        for slot in page.slots
        if isinstance(slot, ValueSlot | TableSlot)
    }
    lines = []
    for metric in draft.metrics:
        slot = shown.get(metric)
        if slot is None:
            continue
        readings = []
        for example in examples:
            block = example.reference.block(slot)
            if isinstance(block, TextBlock | ValueBlock):
                readings.append(f"{block.text} ({example.name})")
            elif isinstance(block, TableBlock):
                rows = "; ".join(", ".join(row) for row in block.rows)
                readings.append(f"{rows} ({example.name})")
        lines.append(f"- {metric}: " + " | ".join(readings))
    return lines
