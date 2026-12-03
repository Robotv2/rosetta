import math
from collections.abc import Mapping
from numbers import Real
from typing import Any

import pandas as pd
from babel import Locale
from babel.numbers import format_decimal
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from rosetta.contracts import BoundInputs
from rosetta.formatting import ValueFormat, format_value
from rosetta.images import to_content_block
from rosetta.metrics import scalar
from rosetta.profiling import format_value as format_raw
from rosetta.renderers.markdown import markdown_table
from rosetta.spec import OutputSpec, TextSlot, TransformationSpec

DOCUMENT_CHARS = 4000


def writing_messages(
    slot: TextSlot,
    spec: TransformationSpec,
    results: Mapping[str, pd.DataFrame],
    bound: BoundInputs,
) -> list[BaseMessage]:
    """Messages asking the model to write one text slot from the figures and inputs it declares."""
    sections = [f"Instructions: {slot.instructions}"]
    figures = figure_lines(slot, spec, results)
    if figures:
        sections.append("Figures:\n" + "\n".join(figures))
    documents = document_texts(slot, bound)
    if documents:
        sections.append("Documents:\n\n" + "\n\n".join(documents))
    images = [role for role in slot.inputs if role in bound.images]
    if images:
        names = ", ".join(f"{role} ({bound.images[role].source.name})" for role in images)
        sections.append(f"Images attached: {names}")

    content: list[str | dict[str, Any]] = [{"type": "text", "text": "\n\n".join(sections)}]
    content += [dict(to_content_block(bound.images[role])) for role in images]
    return [SystemMessage(content=_rules(spec.output, slot)), HumanMessage(content=content)]


def context_texts(
    slot: TextSlot,
    spec: TransformationSpec,
    results: Mapping[str, pd.DataFrame],
    bound: BoundInputs,
) -> list[str]:
    """Everything the model was shown as text; the number check accepts what appears here."""
    return [slot.instructions, *figure_lines(slot, spec, results), *document_texts(slot, bound)]


def figure_lines(
    slot: TextSlot, spec: TransformationSpec, results: Mapping[str, pd.DataFrame]
) -> list[str]:
    metrics = {metric.name: metric for metric in spec.metrics}
    lines = []
    for name in slot.metrics:
        metric = metrics[name]
        note = f" ({metric.description})" if metric.description else ""
        if metric.is_scalar:
            value = _display(scalar(results[name]), metric.format, spec.output, metric.decimals)
            lines.append(f"- {name}: {value}{note}")
        else:
            frame = results[name]
            columns = [str(column) for column in frame.columns]
            rows = [
                [
                    _display(value, metric.formats.get(column), spec.output)
                    for column, value in zip(columns, row, strict=True)
                ]
                for row in frame.itertuples(index=False)
            ]
            lines.append(f"- {name}{note}:\n{markdown_table(columns, rows)}")
    return lines


def document_texts(slot: TextSlot, bound: BoundInputs) -> list[str]:
    texts = []
    for role in slot.inputs:
        document = bound.documents.get(role)
        if document is None:
            continue
        text = document.text
        if len(text) > DOCUMENT_CHARS:
            text = text[:DOCUMENT_CHARS] + " [truncated]"
        texts.append(f"### {role} ({document.source.name})\n{text}")
    return texts


def _rules(output: OutputSpec, slot: TextSlot) -> str:
    language = Locale.parse(output.language.replace("-", "_")).get_display_name("en")
    rules = [
        "Use only the figures listed in the request. Never compute, estimate or invent a number.",
        "Copy every figure exactly as it is written, including its unit.",
        "The names before the figures are identifiers: never write them, "
        "describe each figure in plain words.",
        "Write plain text: no Markdown, no title, no bullet points.",
    ]
    if slot.max_chars is not None:
        rules.append(f"Write at most {slot.max_chars} characters.")
    tone = f" The tone is {output.tone}." if output.tone else ""
    listed = "\n".join(f"- {rule}" for rule in rules)
    return f"You write one passage of a document, in {language}.{tone}\nRules:\n{listed}"


def _display(
    value: Any, style: ValueFormat | None, output: OutputSpec, decimals: int | None = None
) -> str:
    if style is None and decimals is not None and isinstance(value, Real) and not math.isnan(value):
        pattern = "#,##0" + ("." + "0" * decimals if decimals else "")
        language = output.language.replace("-", "_")
        return format_decimal(float(value), format=pattern, locale=language)
    if style is None:
        return format_raw(value)
    return format_value(value, style, output.language, output.currency)
