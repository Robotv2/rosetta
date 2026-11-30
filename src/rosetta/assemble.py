from collections.abc import Mapping
from typing import Any

import pandas as pd

from rosetta.contracts import BoundInputs
from rosetta.formatting import ValueFormat, format_value
from rosetta.metrics import scalar
from rosetta.output import (
    Block,
    ChartBlock,
    ImageBlock,
    OutputDocument,
    Page,
    TableBlock,
    TextBlock,
    ValueBlock,
)
from rosetta.profiling import format_value as format_raw
from rosetta.spec import (
    ChartSlot,
    ImageSlot,
    Metric,
    OutputSpec,
    Slot,
    StaticSlot,
    TableSlot,
    TextSlot,
    TransformationSpec,
    ValueSlot,
)


def build_document(
    spec: TransformationSpec,
    bound: BoundInputs,
    results: Mapping[str, pd.DataFrame],
    texts: Mapping[str, str] | None = None,
) -> OutputDocument:
    """Turn computed metrics and written texts into format-independent content.

    Text slots without a written text get a visible '[slot id]' marker.
    """
    builder = _Builder(spec, bound, results, texts or {})
    pages = [
        Page(page.title, [builder.block(slot) for slot in page.slots]) for page in spec.output.pages
    ]
    return OutputDocument(title=spec.name, language=spec.output.language, pages=pages)


class _Builder:
    def __init__(
        self,
        spec: TransformationSpec,
        bound: BoundInputs,
        results: Mapping[str, pd.DataFrame],
        texts: Mapping[str, str],
    ) -> None:
        self.metrics: dict[str, Metric] = {metric.name: metric for metric in spec.metrics}
        self.output: OutputSpec = spec.output
        self.bound = bound
        self.results = results
        self.texts = texts

    def block(self, slot: Slot) -> Block:
        match slot:
            case ValueSlot():
                metric = self.metrics[slot.metric]
                value = scalar(self.results[slot.metric])
                return ValueBlock(
                    slot=slot.id,
                    target=slot.target,
                    text=self.format(value, slot.format or metric.format),
                    label=slot.label or metric.description or metric.name,
                )
            case TextSlot():
                text = self.texts.get(slot.id, f"[{slot.id}]")
                return TextBlock(slot=slot.id, target=slot.target, text=text)
            case StaticSlot():
                return TextBlock(slot=slot.id, target=slot.target, text=slot.text)
            case TableSlot():
                return self.table(slot)
            case ChartSlot():
                return self.chart(slot)
            case ImageSlot():
                image = self.bound.images[slot.input]
                return ImageBlock(
                    slot=slot.id,
                    target=slot.target,
                    name=image.source.name,
                    mime_type=image.mime_type,
                    data=image.data,
                )
        raise TypeError(f"Unsupported slot {slot!r}")

    def table(self, slot: TableSlot) -> TableBlock:
        frame = self.results[slot.metric]
        formats = {**self.metrics[slot.metric].formats, **slot.formats}
        columns = [str(column) for column in frame.columns]
        rows = [
            [
                self.format(value, formats.get(column))
                for column, value in zip(columns, row, strict=True)
            ]
            for row in frame.itertuples(index=False)
        ]
        return TableBlock(slot=slot.id, target=slot.target, columns=columns, rows=rows)

    def chart(self, slot: ChartSlot) -> ChartBlock:
        frame = self.results[slot.metric]
        numeric = [
            str(column)
            for column in frame.columns[1:]
            if pd.api.types.is_numeric_dtype(frame[column])
            and not pd.api.types.is_bool_dtype(frame[column])
        ]
        if not numeric:
            raise ValueError(
                f"Slot '{slot.id}': '{slot.metric}' needs a numeric column after its first column"
            )
        return ChartBlock(
            slot=slot.id,
            target=slot.target,
            chart=slot.chart,
            categories=[self.format(value, slot.category_format) for value in frame.iloc[:, 0]],
            series={column: [float(value) for value in frame[column]] for column in numeric},
        )

    def format(self, value: Any, style: ValueFormat | None) -> str:
        if style is None:
            return format_raw(value)
        return format_value(value, style, self.output.language, self.output.currency)
