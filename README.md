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

- **Spec**: a YAML file that declares the expected inputs (by role and file pattern), the
  figures to compute as declarative queries, and the pages of the output with their slots.
- **Apply**: bind new files to the spec, compute every figure with pandas, let an LLM write the
  text slots from those figures only, check that each number it cites was provided, then render.
- **Learn** (in progress): draft the spec from example inputs and reference outputs.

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
rosetta inspect inputs/                          # profile tables, documents and images
rosetta check spec.yaml inputs/                  # validate inputs and compute the figures
rosetta render spec.yaml inputs/ -o review.pptx  # build the output without calling a model
rosetta apply spec.yaml inputs/ -o review.pptx   # same, with the text slots written by the model
```

`--format markdown` renders the same spec to another format. `apply` exits with code 2 when the
file was written but a text still cites a number that is not among the computed figures.

## Development

```bash
uv run pytest
uv run ruff check .
uv run mypy
```

## License

MIT
