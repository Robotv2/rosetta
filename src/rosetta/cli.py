import json
from pathlib import Path
from typing import Annotated

import typer

from rosetta import __version__
from rosetta.profiling import ColumnProfile, TableProfile, profile_table
from rosetta.readers import UnsupportedFormatError, read_tables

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
    paths: Annotated[list[Path], typer.Argument(exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json", help="Print profiles as JSON.")] = False,
    sample: Annotated[int, typer.Option(min=0, help="Number of sample rows.")] = 5,
) -> None:
    """Show the tables found in CSV and Excel files."""
    try:
        tables = [table for path in paths for table in read_tables(path)]
    except UnsupportedFormatError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    profiles = [profile_table(table, sample_rows=sample) for table in tables]

    if as_json:
        payload = [profile.model_dump(mode="json") for profile in profiles]
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        typer.echo("\n\n".join(_render_profile(profile) for profile in profiles))


def _render_profile(profile: TableProfile) -> str:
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
