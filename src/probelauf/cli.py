"""Command line interface."""

from typing import Annotated

import typer

from probelauf import __version__

app = typer.Typer(
    help="Trial runs for your agents before they meet real users.", no_args_is_help=True
)


def _version_callback(value: bool) -> None:
    """Print the version and exit when ``--version`` is set."""
    if value:
        typer.echo(f"probelauf {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version."),
    ] = None,
) -> None:
    """Trial runs for your agents before they meet real users."""
