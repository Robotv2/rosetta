from rosetta.align import align, align_texts, similarity
from rosetta.output import OutputDocument, Page, TextBlock, ValueBlock

REVENUE = "Revenue was $77.7 billion and increased 18%."
INCOME = "Operating income was $38.0 billion and increased 24%."
CLOUD = "Microsoft Cloud revenue increased 26% to $49.1 billion."


def document(*texts: str) -> OutputDocument:
    blocks = [ValueBlock(slot="revenue", text="$77.7B", label="Revenue")]
    slots = ["text", *(f"text_{n}" for n in range(2, len(texts) + 1))]
    blocks += [TextBlock(slot=slot, text=text) for slot, text in zip(slots, texts, strict=True)]
    return OutputDocument(title="Results", language="en", pages=[Page("Results", blocks)])


def slots(reference: OutputDocument) -> dict[str, str]:
    return {block.text: block.slot for block in reference.blocks()}


def test_numbers_do_not_change_the_similarity() -> None:
    assert similarity(REVENUE, "Revenue was $81.3 billion and increased 17%.") == 1.0
    assert similarity(REVENUE, CLOUD) < 0.5


def test_identical_documents_pair_every_text() -> None:
    assert align([REVENUE, INCOME, CLOUD], [REVENUE, INCOME, CLOUD]) == {0: 0, 1: 1, 2: 2}


def test_an_inserted_paragraph_does_not_shift_the_others() -> None:
    first = document(REVENUE, INCOME, CLOUD)
    later = document(REVENUE, "The board declared a new dividend this quarter.", INCOME, CLOUD)

    aligned = slots(align_texts(first, later))

    assert aligned[REVENUE] == "text"
    assert aligned[INCOME] == "text_2"
    assert aligned[CLOUD] == "text_3"
    assert aligned["The board declared a new dividend this quarter."] not in {
        "text",
        "text_2",
        "text_3",
        "text_4",
        "revenue",
    }


def test_blocks_other_than_text_keep_their_slot() -> None:
    first = document(REVENUE)
    aligned = align_texts(first, document(INCOME, REVENUE))

    assert slots(aligned)["$77.7B"] == "revenue"
    assert slots(aligned)[REVENUE] == "text"
