import typer

from rosetta import __version__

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


if __name__ == "__main__":
    app()
