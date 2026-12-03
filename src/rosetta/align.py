import difflib
import re
from collections.abc import Sequence
from dataclasses import replace

from rosetta.naming import UniqueIds
from rosetta.output import Block, OutputDocument, Page, TextBlock

MIN_SIMILARITY = 0.3
_WORD = re.compile(r"\w+")


def similarity(first: str, second: str) -> float:
    """How much two passages share their wording, whatever the numbers they cite."""
    return difflib.SequenceMatcher(None, _words(first), _words(second), autojunk=False).ratio()


def align(
    first: Sequence[str], other: Sequence[str], minimum: float = MIN_SIMILARITY
) -> dict[int, int]:
    """Pair passages of two documents in reading order, skipping those without a counterpart.

    Returns, for each paired passage of the first document, the position of its counterpart.
    """
    scores = [[similarity(a, b) for b in other] for a in first]
    # best[i][j]: the highest total similarity when pairing first[i:] with other[j:].
    best = [[0.0] * (len(other) + 1) for _ in range(len(first) + 1)]
    for i in reversed(range(len(first))):
        for j in reversed(range(len(other))):
            paired = scores[i][j] + best[i + 1][j + 1] if scores[i][j] >= minimum else -1.0
            best[i][j] = max(paired, best[i + 1][j], best[i][j + 1])
    pairs: dict[int, int] = {}
    i = j = 0
    while i < len(first) and j < len(other):
        if scores[i][j] >= minimum and best[i][j] == scores[i][j] + best[i + 1][j + 1]:
            pairs[i] = j
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def align_texts(first: OutputDocument, other: OutputDocument) -> OutputDocument:
    """Give the text blocks of another example the slot of their counterpart in the first one.

    Positional slots ('text', 'text_2'...) shift when a paragraph is added or removed; texts
    without a counterpart get a slot of their own, so they are left out like any missing block.
    """
    mine = [block for block in first.blocks() if isinstance(block, TextBlock)]
    theirs = [block for block in other.blocks() if isinstance(block, TextBlock)]
    pairs = align([block.text for block in mine], [block.text for block in theirs])
    slots = {theirs[j].slot: mine[i].slot for i, j in pairs.items()}
    ids = UniqueIds()
    for block in [*first.blocks(), *other.blocks()]:
        ids.new(block.slot)
    for block in theirs:
        slots.setdefault(block.slot, ids.new("text"))

    def renamed(block: Block) -> Block:
        return replace(block, slot=slots[block.slot]) if isinstance(block, TextBlock) else block

    pages = [Page(page.title, [renamed(block) for block in page.blocks]) for page in other.pages]
    return replace(other, pages=pages)


def _words(text: str) -> list[str]:
    return _WORD.findall(re.sub(r"\d", "0", text.lower()))
