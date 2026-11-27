# Rosetta

Rosetta learns how a set of input files is turned into an output document, stores that
knowledge as a reusable spec, and replays it on new inputs.

The typical use case is recurring reporting: given last month's spreadsheets and the analysis
written from them, Rosetta extracts a spec describing the transformation. Next month, pointing
the spec at the new spreadsheets is enough to produce the updated document.

## How it works

- **Learn**: profile the example inputs and outputs, draft a spec with an LLM, replay it on the
  examples and refine it until the generated output matches the reference.
- **Apply**: validate new inputs against the spec, compute the figures it defines, then generate
  and render the output.

Both workflows are implemented as LangGraph state graphs on top of LangChain chat models, so any
provider supported by `init_chat_model` can be used.

## Installation

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra anthropic
cp .env.example .env
```

## Usage

```bash
uv run rosetta --help
```

## Development

```bash
uv run pytest
uv run ruff check .
uv run mypy
```

## License

MIT
