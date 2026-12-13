"""Live progress of ``run`` and ``draft`` on stderr.

Each finished attempt or trace prints one line, which stays in the scrollback. Below the
lines, a progress bar shows how far the work is and the time left; it disappears at the
end. Without a terminal there is no bar, only the lines.
"""

from collections.abc import Generator
from contextlib import contextmanager

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from probelauf._text import shorten
from probelauf.cli.constants import ERROR_CHARS
from probelauf.cli.render import status
from probelauf.drafting.events import (
    AttemptRejected,
    DraftEvent,
    DraftingStarted,
    DraftListener,
    DraftValidating,
    DraftWritten,
    TraceFailed,
    TraceStarted,
)
from probelauf.optimizing.events import (
    EvaluationStarted,
    OptimizationStarted,
    OptimizeEvent,
    OptimizeListener,
    Proposing,
    RoundFinished,
)
from probelauf.running.events import (
    AttemptFinished,
    Notice,
    RunEvent,
    RunInterrupted,
    RunListener,
    RunStarted,
)


class _Bar:
    """A progress bar on a console that may not exist yet, and lines above it."""

    def __init__(self, progress: Progress) -> None:
        self.progress = progress
        self.task: TaskID | None = None

    def start(self, description: str, total: int) -> None:
        if self.task is not None:
            self.progress.remove_task(self.task)
        self.task = self.progress.add_task(description, total=total)

    def advance(self) -> None:
        if self.task is not None:
            self.progress.advance(self.task)

    def line(self, text: Text) -> None:
        self.progress.console.print(text)

    def hanging(self, prefix: Text, body: Text) -> None:
        """Print ``prefix`` and ``body`` with wrapped lines of the body under its start."""
        grid = Table.grid()
        grid.add_column(no_wrap=True)
        grid.add_column()
        grid.add_row(prefix, body)
        self.progress.console.print(grid)


@contextmanager
def _bar(console: Console) -> Generator[_Bar]:
    progress = Progress(
        TextColumn("[muted]{task.description}"),
        BarColumn(complete_style="title", finished_style="good"),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TextColumn("[muted]left"),
        TimeRemainingColumn(),
        console=console,
        transient=True,
        disable=not console.is_terminal,
    )
    with progress:
        yield _Bar(progress)


@contextmanager
def run_progress(console: Console) -> Generator[RunListener]:
    """Show a run's progress while the block runs.

    Args:
        console (Console): Where to write, the stderr console.

    Yields:
        RunListener: Pass it to :func:`~probelauf.running.run.run` as ``on_event``.
    """
    with _bar(console) as bar:

        def on_event(event: RunEvent) -> None:
            match event:
                case RunStarted():
                    bar.line(
                        Text.assemble(
                            ("run ", "muted"),
                            (event.run_id, "id"),
                            (f"  {event.scenarios} scenario(s) × {event.k}, config ", "muted"),
                            event.config,
                        )
                    )
                    bar.start("attempts", event.attempts)
                case AttemptFinished():
                    bar.line(_attempt_line(event))
                    bar.advance()
                case RunInterrupted():
                    bar.line(Text("⚠ interrupted: the results so far are saved", style="warn"))
                case Notice():
                    bar.hanging(Text("⚠ ", style="warn"), Text(event.message, style="warn"))

        yield on_event


def _attempt_line(event: AttemptFinished) -> Text:
    r = event.result
    line = Text.assemble(
        status(r.status, width=7),
        "  ",
        (r.scenario_id, "id"),
        (f" #{r.repeat}", "muted"),
        (f"  {r.duration_s:.1f}s", "muted"),
    )
    if r.error:
        line.append(f"  {r.error_type or 'error'}: {shorten(r.error, ERROR_CHARS)}", style="warn")
    else:
        failed = [c.name for c in r.checks if not c.passed]
        if failed:
            line.append(f"  failed: {', '.join(failed)}", style="bad")
    return line


@contextmanager
def draft_progress(console: Console) -> Generator[DraftListener]:
    """Show drafting progress while the block runs.

    Args:
        console (Console): Where to write, the stderr console.

    Yields:
        DraftListener: Pass it to :func:`~probelauf.drafting.pipeline.draft_traces` as
        ``on_event``.
    """
    with _bar(console) as bar:

        def on_event(event: DraftEvent) -> None:
            match event:
                case DraftingStarted():
                    bar.line(
                        Text(
                            f"drafting {event.traces} trace(s), "
                            f"up to {event.max_attempts} attempt(s) each",
                            style="muted",
                        )
                    )
                    bar.start("traces", event.traces)
                case TraceStarted():
                    turn = (
                        f"turn {event.turn}"
                        if event.turn is not None
                        else "turn picked by the drafter"
                    )
                    bar.line(
                        Text.assemble(
                            ("▸ ", "muted"),
                            (event.trace_id, "id"),
                            (f"  {turn}, {event.rating} feedback", "muted"),
                        )
                    )
                case AttemptRejected():
                    first = event.error.splitlines()[0] if event.error else ""
                    bar.hanging(
                        Text("  ⚠ ", style="warn"),
                        Text(
                            f"attempt {event.attempt} rejected: {shorten(first, ERROR_CHARS)}",
                            style="warn",
                        ),
                    )
                case DraftValidating():
                    bar.line(Text(f"  validating against {event.config}", style="muted"))
                case DraftWritten():
                    bar.line(
                        Text.assemble(
                            ("  ✓ ", "good"),
                            (event.draft_id, "id"),
                            (f"  {event.attempts} attempt(s), validation ", "muted"),
                            status(event.validation),
                            (f"  {_duration(event.duration_s)}", "muted"),
                        )
                    )
                    bar.advance()
                case TraceFailed():
                    bar.line(
                        Text.assemble(
                            ("  ✗ failed", "bad"),
                            (
                                f" after {event.attempts} attempt(s)  "
                                f"{_duration(event.duration_s)}",
                                "muted",
                            ),
                        )
                    )
                    bar.advance()
                case Notice():
                    bar.hanging(Text("⚠ ", style="warn"), Text(event.message, style="warn"))

        yield on_event


@contextmanager
def optimize_progress(console: Console) -> Generator[OptimizeListener]:
    """Show an optimization's progress while the block runs.

    One line per phase and round, and a progress bar for the run in progress. Single
    attempts aren't listed; each run ends with its pass count.

    Args:
        console (Console): Where to write, the stderr console.

    Yields:
        OptimizeListener: Pass it to :func:`~probelauf.optimizing.optimize.optimize` as
        ``on_event``.
    """
    with _bar(console) as bar:
        counts = [0, 0, 0]
        total = [0]

        def on_event(event: OptimizeEvent) -> None:
            match event:
                case OptimizationStarted():
                    bar.line(
                        Text.assemble(
                            ("optimize ", "muted"),
                            (event.optimization_id, "id"),
                            (
                                f"  {event.train} training / {event.test} test scenario(s) "
                                f"× {event.k}, up to {event.rounds} round(s)",
                                "muted",
                            ),
                        )
                    )
                case EvaluationStarted():
                    bar.line(
                        Text.assemble(("▸ ", "muted"), event.label, (f" on {event.split}", "muted"))
                    )
                case RunStarted():
                    counts[:], total[0] = [0, 0, 0], event.attempts
                    bar.start("attempts", event.attempts)
                case AttemptFinished():
                    r = event.result
                    counts[0 if r.status == "pass" else 1 if r.status == "fail" else 2] += 1
                    bar.advance()
                    if sum(counts) == total[0]:
                        bar.line(_passed_line(*counts))
                case Proposing():
                    bar.line(Text(f"▸ round {event.round}: asking the optimizer", style="muted"))
                case RoundFinished():
                    bar.hanging(
                        Text(
                            "  ✓ kept  " if event.accepted else "  · not kept  ",
                            style="good" if event.accepted else "muted",
                        ),
                        Text(event.reason),
                    )
                case RunInterrupted():
                    bar.line(Text("⚠ interrupted: the results so far are saved", style="warn"))
                case Notice():
                    bar.hanging(Text("⚠ ", style="warn"), Text(event.message, style="warn"))

        yield on_event


def _passed_line(passed: int, failed: int, errors: int) -> Text:
    line = Text.assemble(("  passed ", "muted"), f"{passed}/{passed + failed}")
    if errors:
        line.append(f"  {errors} error(s)", style="warn")
    return line


def _duration(seconds: float) -> str:
    seconds = round(seconds)
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"
