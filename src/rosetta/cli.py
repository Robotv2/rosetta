import json
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from rosetta import __version__
from rosetta.contracts import bind_inputs
from rosetta.formatting import format_value
from rosetta.metrics import evaluate_metrics, scalar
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
from rosetta.sources import load_inputs
from rosetta.spec import Metric, OutputSpec, load_spec

app = typer.Typer(
    name="rosetta",
    help="Learn a document transformation from examples and replay it on new inputs.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    pass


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


def _display_value(metric: Metric, result: pd.DataFrame, output: OutputSpec) -> str:
    value = scalar(result)
    if metric.format is None:
        return format_raw(value)
    return format_value(value, metric.format, output.language, output.currency)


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
