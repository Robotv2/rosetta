import json
import os
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer
from dotenv import load_dotenv

from rosetta import __version__
from rosetta.assemble import build_document
from rosetta.config import get_settings
from rosetta.contracts import bind_inputs
from rosetta.formatting import format_value
from rosetta.graphs.apply import apply_spec
from rosetta.graphs.learn import Pair, learn_spec
from rosetta.llm import chat_model
from rosetta.metrics import evaluate_metrics, scalar
from rosetta.outlines import read_outline
from rosetta.output import Block, ChartBlock, ImageBlock, TableBlock, TextBlock, ValueBlock
from rosetta.profiling import (
    ColumnProfile,
    DocumentProfile,
    ImageProfile,
    TableProfile,
    profile_document,
    profile_image,
    profile_table,
)
from rosetta.profiling import format_value as format_raw
from rosetta.readers import InputError
from rosetta.renderers import render as render_document
from rosetta.sources import load_inputs
from rosetta.spec import Metric, OutputSpec, TextSlot, load_spec, save_spec

app = typer.Typer(
    name="rosetta",
    help="Learn a document transformation from examples and replay it on new inputs.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    # Provider SDKs read their keys (ANTHROPIC_API_KEY, OPENAI_API_KEY...) from the environment.
    load_dotenv(Path.cwd() / ".env")


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def inspect(
    paths: Annotated[list[Path], typer.Argument(exists=True)],
    as_json: Annotated[bool, typer.Option("--json", help="Print profiles as JSON.")] = False,
    sample: Annotated[int, typer.Option(min=0, help="Number of sample rows per table.")] = 5,
) -> None:
    """Describe the tables, documents and images found in files or directories."""
    try:
        inputs = load_inputs(paths)
    except InputError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    tables = [profile_table(table, sample_rows=sample) for table in inputs.tables]
    documents = [profile_document(document) for document in inputs.documents]
    images = [profile_image(image) for image in inputs.images]

    if as_json:
        payload = {
            "tables": [profile.model_dump(mode="json") for profile in tables],
            "documents": [profile.model_dump(mode="json") for profile in documents],
            "images": [profile.model_dump(mode="json") for profile in images],
        }
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    blocks = [_render_table(profile) for profile in tables]
    blocks += [_render_document(profile) for profile in documents]
    blocks += [_render_image(profile) for profile in images]
    typer.echo("\n\n".join(blocks) if blocks else "No supported files found.")


@app.command()
def outline(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="A finished document.")],
) -> None:
    """Show the blocks found in a reference document and where each one sits."""
    try:
        document = read_outline(path)
    except ValueError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    lines = [f"{path.name}  ({document.title})"]
    for number, page in enumerate(document.pages, start=1):
        lines += ["", f"Page {number}" + (f": {page.title}" if page.title else "")]
        rows = [_describe_block(block) for block in page.blocks]
        widths = [max((len(row[index]) for row in rows), default=0) for index in range(3)]
        lines += [
            "  "
            + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=False))
            + f"  {row[3]}"
            for row in rows
        ]
    typer.echo("\n".join(lines))


@app.command()
def check(
    spec_path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Spec file.")],
    paths: Annotated[list[Path], typer.Argument(exists=True, help="Input files or folders.")],
) -> None:
    """Check inputs against a spec and compute its metrics, without calling a model."""
    try:
        spec = load_spec(spec_path)
        bound = bind_inputs(spec.inputs, load_inputs(paths))
        results = evaluate_metrics(spec.metrics, bound.tables)
        values = {
            metric.name: _display_value(metric, results[metric.name], spec.output)
            for metric in spec.metrics
            if metric.is_scalar
        }
    except ValueError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error

    lines = ["Inputs"]
    for name in bound.tables.names():
        table = bound.tables.get(name)
        sheet = f", sheet {table.sheet}" if table.sheet else ""
        lines.append(f"  {name}: {table.source.name}{sheet}, {len(table.frame)} rows")
    lines += [f"  {role}: {doc.source.name}" for role, doc in bound.documents.items()]
    lines += [f"  {role}: {image.source.name}" for role, image in bound.images.items()]
    if values:
        lines += ["", "Values"]
        for metric in spec.metrics:
            if metric.name in values:
                note = f"  ({metric.description})" if metric.description else ""
                lines.append(f"  {metric.name}: {values[metric.name]}{note}")
    for metric in spec.metrics:
        if metric.name not in values:
            title = f"{metric.name} - {metric.description}" if metric.description else metric.name
            result = results[metric.name].to_csv(index=False, lineterminator="\n").rstrip("\n")
            lines += ["", title, result]
    typer.echo("\n".join(lines))


@app.command()
def render(
    spec_path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Spec file.")],
    paths: Annotated[list[Path], typer.Argument(exists=True, help="Input files or folders.")],
    output: Annotated[Path, typer.Option("--output", "-o", dir_okay=False, help="File to write.")],
    output_format: Annotated[
        str | None, typer.Option("--format", help="Overrides the spec format, e.g. markdown.")
    ] = None,
) -> None:
    """Build the output from the inputs without calling a model; text slots get a marker."""
    try:
        spec = load_spec(spec_path)
        chosen = output_format or spec.output.format
        template = _template_path(spec.output, spec_path, chosen)
        bound = bind_inputs(spec.inputs, load_inputs(paths))
        document = build_document(spec, bound, evaluate_metrics(spec.metrics, bound.tables))
        render_document(document, chosen, output, template)
    except ValueError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"Wrote {output}")


@app.command()
def apply(
    spec_path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Spec file.")],
    paths: Annotated[list[Path], typer.Argument(exists=True, help="Input files or folders.")],
    output: Annotated[Path, typer.Option("--output", "-o", dir_okay=False, help="File to write.")],
    output_format: Annotated[
        str | None, typer.Option("--format", help="Overrides the spec format, e.g. markdown.")
    ] = None,
    model: Annotated[
        str | None, typer.Option("--model", help="Overrides ROSETTA_MODEL, e.g. openai:gpt-4.1.")
    ] = None,
) -> None:
    """Write the output with text slots drafted by the model and checked against the figures.

    Exit code 2 means the file was written but some texts need a review.
    """
    try:
        spec = load_spec(spec_path)
        chat = chat_model(get_settings(), model)
        chosen = output_format or spec.output.format
        template = _template_path(spec.output, spec_path, chosen)
        bound = bind_inputs(spec.inputs, load_inputs(paths))
        result = apply_spec(chat, spec, bound, output, chosen, template)
    except ValueError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    except Exception as error:
        # Provider SDKs raise their own exception types (authentication, rate limits, network).
        typer.echo(f"Error: the model call failed ({type(error).__name__}: {error})", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"Wrote {output}")
    for issue in result.issues:
        typer.echo(f"Review {issue}", err=True)
    if result.issues:
        raise typer.Exit(code=2)


@app.command()
def learn(
    examples: Annotated[
        list[Path],
        typer.Argument(
            exists=True,
            help="Pairs of an input folder (or file) and the document made from it.",
        ),
    ],
    output: Annotated[Path, typer.Option("--output", "-o", dir_okay=False, help="Spec to write.")],
    model: Annotated[
        str | None, typer.Option("--model", help="Overrides ROSETTA_MODEL, e.g. openai:gpt-4.1.")
    ] = None,
) -> None:
    """Learn a spec from examples: input files and the document that was made from them.

    Exit code 2 means the spec was written but some blocks could not be learned.
    """
    if len(examples) % 2:
        typer.echo("Error: give pairs of paths: inputs, then the document made from them", err=True)
        raise typer.Exit(code=1)
    pairs = [
        Pair(inputs, reference)
        for inputs, reference in zip(examples[::2], examples[1::2], strict=True)
    ]
    try:
        chat = chat_model(get_settings(), model)
        result = learn_spec(chat, pairs, _relative(pairs[0].reference, output.parent))
        save_spec(result.spec, output)
    except ValueError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    except Exception as error:
        # Provider SDKs raise their own exception types (authentication, rate limits, network).
        typer.echo(f"Error: the model call failed ({type(error).__name__}: {error})", err=True)
        raise typer.Exit(code=1) from error

    slots = result.spec.output.slots
    texts = sum(1 for slot in slots if isinstance(slot, TextSlot))
    score = result.score
    lines = [
        f"Wrote {output}",
        f"  {len(slots)} slots: {len(slots) - texts} rebuilt by code, {texts} written by the model",
    ]
    if result.searched:
        lines.append(f"  Found by the search agent: {', '.join(result.searched)}")
    lines.append(
        f"  Replayed on the examples: {score.reproduced} of {score.total} blocks "
        "identical to the references"
    )
    typer.echo("\n".join(lines))
    for problem in [*result.notes, *score.misses]:
        typer.echo(f"Review {problem}", err=True)
    if result.notes or score.misses:
        raise typer.Exit(code=2)


def _relative(path: Path, start: Path) -> str:
    try:
        return Path(os.path.relpath(path, start)).as_posix()
    except ValueError:
        # Windows cannot express a path on another drive relatively.
        return path.resolve().as_posix()


def _template_path(output: OutputSpec, spec_path: Path, chosen_format: str) -> Path | None:
    # A pptx template is meaningless when the same spec is rendered to another format.
    if output.template is None or chosen_format != output.format:
        return None
    path = spec_path.parent / output.template
    if not path.is_file():
        raise ValueError(f"Template '{output.template}' not found next to {spec_path.name}")
    return path


def _display_value(metric: Metric, result: pd.DataFrame, output: OutputSpec) -> str:
    value = scalar(result)
    if metric.format is None:
        return format_raw(value)
    return format_value(value, metric.format, output.language, output.currency)


def _describe_block(block: Block) -> tuple[str, str, str, str]:
    match block:
        case TextBlock() | ValueBlock():
            kind = "value" if isinstance(block, ValueBlock) else "text"
            label = f"{block.label}: " if isinstance(block, ValueBlock) and block.label else ""
            text = (label + block.text).replace("\n", " / ")
            summary = text if len(text) <= 60 else text[:57] + "..."
        case TableBlock():
            kind = "table"
            summary = f"{len(block.rows)} rows, columns {', '.join(block.columns)}"
        case ChartBlock():
            kind = "chart"
            summary = (
                f"{block.chart}, {len(block.categories)} categories, "
                f"series {', '.join(block.series)}"
            )
        case ImageBlock():
            kind = "image"
            summary = f"{block.mime_type}, {len(block.data)} bytes"
    return block.slot, kind, block.target or "-", summary


def _render_document(profile: DocumentProfile) -> str:
    pages = "1 page" if profile.pages == 1 else f"{profile.pages} pages"
    header = f"{profile.name}  ({profile.source.name}, {pages}, {profile.characters} characters)"
    body = profile.excerpt if profile.has_text else "No extractable text, possibly a scan."
    return f"{header}\n  {body}"


def _render_image(profile: ImageProfile) -> str:
    return (
        f"{profile.name}  ({profile.source.name}, {profile.mime_type}, "
        f"{profile.width}x{profile.height}, {profile.size_bytes} bytes)"
    )


def _render_table(profile: TableProfile) -> str:
    lines = [f"{profile.name}  ({profile.source.name}, {profile.rows} rows)"]
    width = max((len(column.name) for column in profile.columns), default=0)
    lines += [f"  {column.name:<{width}}  {_describe_column(column)}" for column in profile.columns]
    return "\n".join(lines)


def _describe_column(column: ColumnProfile) -> str:
    summary = f"{column.dtype:<8} {column.non_null} values, {column.unique} distinct"
    if column.minimum is not None:
        summary += f", {column.minimum} to {column.maximum}"
    elif column.examples:
        summary += f", e.g. {', '.join(column.examples)}"
    return summary


if __name__ == "__main__":
    app()
