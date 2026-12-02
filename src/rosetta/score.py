import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from rosetta.assemble import build_document
from rosetta.examples import Example
from rosetta.figures import describe_block, normalize_text
from rosetta.metrics import evaluate_metrics
from rosetta.output import Block, ChartBlock, ImageBlock, TableBlock, TextBlock, ValueBlock
from rosetta.query import QueryError
from rosetta.spec import TextSlot, TransformationSpec


@dataclass(frozen=True)
class Score:
    """Blocks the spec rebuilds exactly as in the references, texts left aside."""

    reproduced: int
    total: int
    written: int
    misses: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.reproduced / self.total if self.total else 1.0


def score_spec(spec: TransformationSpec, examples: Sequence[Example]) -> Score:
    """Replay the spec on every example without a model and compare it with the reference."""
    reproduced = total = written = 0
    misses: list[str] = []
    for example in examples:
        checked = [slot for slot in spec.output.slots if not isinstance(slot, TextSlot)]
        written += len(spec.output.slots) - len(checked)
        total += len(checked)
        try:
            results = evaluate_metrics(spec.metrics, example.bound.tables)
            document = build_document(spec, example.bound, results)
        except (QueryError, ValueError, KeyError) as error:
            misses.append(f"{example.name}: the spec cannot be replayed: {error}")
            continue
        for slot in checked:
            produced, expected = document.block(slot.id), example.reference.block(slot.id)
            if same(produced, expected):
                reproduced += 1
            else:
                misses.append(
                    f"{example.name}: '{slot.id}' reads {describe_block(produced)} "
                    f"instead of {describe_block(expected)}"
                )
    return Score(reproduced, total, written, misses)


def same(produced: Block, expected: Block) -> bool:
    match produced, expected:
        case (TextBlock() | ValueBlock(), TextBlock() | ValueBlock()):
            return normalize_text(produced.text) == normalize_text(expected.text)
        case (TableBlock(), TableBlock()):
            return _cells(produced.rows) == _cells(expected.rows)
        case (ChartBlock(), ChartBlock()):
            return produced.categories == expected.categories and _same_series(
                list(produced.series.values()), list(expected.series.values())
            )
        case (ImageBlock(), ImageBlock()):
            return produced.data == expected.data
    return False


def _same_series(mine: list[list[float]], theirs: list[list[float]]) -> bool:
    if [len(values) for values in mine] != [len(values) for values in theirs]:
        return False
    return all(
        math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
        for left, right in zip(mine, theirs, strict=True)
        for a, b in zip(left, right, strict=True)
    )


def _cells(rows: list[list[str]]) -> list[list[str]]:
    return [[normalize_text(cell) for cell in row] for row in rows]
