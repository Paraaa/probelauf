"""The two consoles of the command line: results on stdout, progress and errors on stderr."""

import sys
from dataclasses import dataclass
from typing import TextIO

from pydantic import BaseModel
from rich.console import Console, RenderableType
from rich.theme import Theme

from probelauf.cli.constants import PIPE_WIDTH, STYLES


@dataclass(frozen=True)
class Consoles:
    """Where the command line writes.

    Attributes:
        out (Console): Results: reports, tables, JSON.
        err (Console): Progress, hints, warnings and errors, so piped results stay clean.
    """

    out: Console
    err: Console

    def result(self, renderable: RenderableType) -> None:
        """Print a rendered result to stdout.

        Args:
            renderable (RenderableType): From :mod:`~probelauf.cli.render`.
        """
        self.out.print(renderable)

    def json(self, model: BaseModel) -> None:
        """Print a model as JSON to stdout: highlighted in a terminal, raw otherwise.

        Raw JSON is never wrapped, so it stays valid when piped into a file or a tool.

        Args:
            model (BaseModel): The command's output model.
        """
        text = model.model_dump_json(indent=2, by_alias=True)
        if self.out.is_terminal:
            self.out.print_json(text)
        else:
            self.out.file.write(text + "\n")


def make_console(file: TextIO) -> Console:
    """Create a console for a stream, with the command line's colours.

    A terminal gets its own width and colours. Anything else (a pipe, a file, a CI log)
    gets no colours and :data:`~probelauf.cli.constants.PIPE_WIDTH` columns; ``NO_COLOR``
    and ``FORCE_COLOR`` override the colour choice, as rich handles them.

    Args:
        file (TextIO): The stream, e.g. ``sys.stdout``.

    Returns:
        Console: The console.
    """
    console = Console(file=file, theme=Theme(STYLES), highlight=False)
    if not console.is_terminal:
        console = Console(file=file, theme=Theme(STYLES), highlight=False, width=PIPE_WIDTH)
    return console


def make_consoles() -> Consoles:
    """Create the consoles for stdout and stderr.

    Returns:
        Consoles: See :class:`Consoles`.
    """
    return Consoles(out=make_console(sys.stdout), err=make_console(sys.stderr))
