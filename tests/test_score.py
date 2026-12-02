from sales_examples import example

from rosetta.examples import Example
from rosetta.output import ChartBlock, ImageBlock, TableBlock, TextBlock
from rosetta.score import same, score_spec
from rosetta.spec import TransformationSpec

NOVEMBER = [9000, 8100, 4800, 3600.5]
DECEMBER = [4800, 3600.5, 8600, 4600]


def spec(column: str = "revenue") -> TransformationSpec:
    return TransformationSpec.model_validate(
        {
            "name": "Sales review",
            "inputs": [{"role": "sales", "kind": "table", "file_pattern": "sales_*.xlsx"}],
            "metrics": [
                {
                    "name": "kpi",
                    "format": "compact_currency",
                    "query": {
                        "table": "sales",
                        "filters": [{"column": "month", "op": "eq", "value": "@latest"}],
                        "aggregations": [{"column": column, "function": "sum"}],
                    },
                }
            ],
            "output": {
                "pages": [
                    {
                        "slots": [
                            {"id": "title", "kind": "static", "text": "Sales review"},
                            {"id": "kpi", "kind": "value", "metric": "kpi"},
                            {"id": "comment", "kind": "text", "instructions": "Comment."},
                        ]
                    }
                ]
            },
        }
    )


def examples(december_kpi: str = "€13.2K") -> list[Example]:
    def blocks(kpi: str) -> list:
        return [
            TextBlock(slot="title", text="Sales review"),
            TextBlock(slot="kpi", text=kpi),
            TextBlock(slot="comment", text="Anything."),
        ]

    return [
        example("november", NOVEMBER, blocks("€8.4K")),
        example("december", DECEMBER, blocks(december_kpi), ("2026-11-01", "2026-12-01")),
    ]


def test_a_faithful_spec_reproduces_every_block_but_the_texts() -> None:
    score = score_spec(spec(), examples())

    assert (score.reproduced, score.total, score.written) == (4, 4, 2)
    assert score.ratio == 1.0
    assert score.misses == []


def test_differences_are_listed() -> None:
    score = score_spec(spec(), examples(december_kpi="€13.3K"))

    assert (score.reproduced, score.total) == (3, 4)
    assert score.misses == ["december: 'kpi' reads kpi: '€13.2K' instead of '€13.3K'"]


def test_a_spec_that_cannot_run_counts_as_missed() -> None:
    score = score_spec(spec(column="units"), examples())

    assert score.reproduced == 0
    assert score.misses[0].startswith("november: the spec cannot be replayed: Metric 'kpi'")


def test_blocks_compare_by_content() -> None:
    chart = ChartBlock(slot="c", categories=["Oct"], series={"revenue": [1.0]})
    assert same(chart, ChartBlock(slot="other", categories=["Oct"], series={"r": [1.0000001]}))
    assert not same(chart, ChartBlock(slot="c", categories=["Nov"], series={"revenue": [1.0]}))
    assert same(
        TableBlock(slot="t", columns=["a"], rows=[["€4.8K"]]),
        TableBlock(slot="t", columns=["A"], rows=[["€4.8 K"]]),
    )
    picture = ImageBlock(slot="i", name="a.png", mime_type="image/png", data=b"png")
    assert same(picture, ImageBlock(slot="i", name="b.png", mime_type="image/png", data=b"png"))
    assert not same(picture, TextBlock(slot="i", text="png"))
