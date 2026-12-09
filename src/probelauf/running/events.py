"""Progress events of a run: what :func:`~probelauf.running.run.run` reports while it works.

A listener receives each event as it happens. The CLI renders them; tests and scripts can
collect them. Events are plain data, never printed by the stage itself.
"""

from collections.abc import Callable
from dataclasses import dataclass

from probelauf.project.store import Result


@dataclass(frozen=True)
class RunStarted:
    """The run directory exists and the environment is set up.

    Attributes:
        run_id (str): The new run's id.
        config (str): Agent config name.
        scenarios (int): Scenarios in the run.
        k (int): Repeats per scenario.
    """

    run_id: str
    config: str
    scenarios: int
    k: int

    @property
    def attempts(self) -> int:
        """int: Attempts the run will make, ``scenarios × k``."""
        return self.scenarios * self.k


@dataclass(frozen=True)
class AttemptFinished:
    """One attempt was graded and written.

    Attributes:
        result (Result): Its result.
    """

    result: Result


@dataclass(frozen=True)
class RunInterrupted:
    """Ctrl-C stopped the run; the results so far are saved.

    Attributes:
        run_id (str): The run.
    """

    run_id: str


@dataclass(frozen=True)
class Notice:
    """Something worth knowing that doesn't stop the work.

    Attributes:
        message (str): One line, e.g. a scenario that an agent doing nothing passes.
    """

    message: str


type RunEvent = RunStarted | AttemptFinished | RunInterrupted | Notice
"""Everything :func:`~probelauf.running.run.run` reports."""

type RunListener = Callable[[RunEvent], None]
"""Receives each event of a run as it happens."""
