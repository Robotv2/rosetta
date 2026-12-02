![rosetta. Learn it once. Replay anytime.](docs/banner.png)

[![CI](https://github.com/Robotv2/rosetta/actions/workflows/ci.yml/badge.svg)](https://github.com/Robotv2/rosetta/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-6b7076)
[![License: MIT](https://img.shields.io/badge/license-MIT-6b7076)](LICENSE)

Rosetta learns how a set of input files, whatever their format, is turned into an output
document. It stores that knowledge as a reusable spec and replays it on new inputs. Figures are
computed by code; the model only writes the text, and every number it cites is checked against
those figures.

![Three input files go through spec.yaml and become both a PowerPoint slide and a Markdown report; next month, new files go through the same spec](docs/overview.png)

## How it works

![Bind, Compute, Write, Check and Render: only Write uses the model, and Check sends a text back for one rewrite when it cites a number that was not computed](docs/pipeline.png)

- **Spec**: a YAML file that declares the expected inputs (by role and file pattern), the
  figures to compute as declarative queries, and the pages of the output with their slots.
- **Learn**: from pairs of inputs and the document made from them, find the query behind each
  number shown. Obvious figures are tried first; an agent with read-only table tools searches
  the others, and a candidate is kept only if it reproduces the number in every example. The
  model then describes each text, and the spec is replayed to count the blocks it rebuilds.

The workflows are LangGraph state graphs on top of LangChain chat models, so any provider
supported by `init_chat_model` can be used.

## Supported formats

|         | Today | Planned |
| ------- | ----- | ------- |
| Inputs  | CSV and Excel, read as tables<br>PDF, Word, PowerPoint, Markdown, text and images, given to the model as context | Structure read from existing documents and decks |
| Outputs | Markdown<br>PowerPoint, from scratch or by filling an existing deck used as a template | Word, Excel |

## Installation

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra anthropic
cp .env.example .env
```

## Usage

```bash
rosetta inspect inputs/                                 # profile tables, documents and images
rosetta outline review.pptx                             # list the blocks of a finished document
rosetta learn nov/ nov.pptx dec/ dec.pptx -o spec.yaml  # learn a spec from examples
rosetta check spec.yaml inputs/                         # validate inputs and compute the figures
rosetta render spec.yaml inputs/ -o review.pptx         # build the output without calling a model
rosetta apply spec.yaml inputs/ -o review.pptx          # same, with the text slots written by the model
```

`--format markdown` renders the same spec to another format. `learn` exits with code 2 when the
spec was written but some blocks could not be learned, `apply` when the file was written but a
text still cites a number that is not among the computed figures.

```text
$ rosetta inspect december/
sales_2026_12/Sales  (sales_2026_12.xlsx, 8 rows)
  month    date     8 values, 4 distinct, 2026-09-01 to 2026-12-01
  region   string   8 values, 2 distinct, e.g. North, South
  product  string   8 values, 3 distinct, e.g. Laptop, Phone, Tablet
  units    integer  8 values, 8 distinct, 3 to 12
  revenue  float    8 values, 8 distinct, 2400.0 to 14406.0

board_memo_v3  (board_memo_v3.docx, 1 page, 58 characters)
  A new laptop contract was signed in the North in December.

market_note  (market_note.pdf, 1 page, 57 characters)
  Market note Demand for laptops stays strong in the North.

revenue_chart  (revenue_chart.png, image/png, 640x360, 6786 bytes)
```

## Development

```bash
uv run pytest
uv run ruff check .
uv run mypy
```

## License

MIT
