"""Progress events of an optimization: what :func:`~probelauf.optimizing.optimize.optimize` reports.

Besides these, the listener receives the :mod:`~probelauf.running.events` of every run the
optimization makes, and a :class:`~probelauf.running.events.Notice` for anything worth
knowing that isn't an error.
"""

from collections.abc import Callable
from dataclasses import dataclass

from probelauf.core.split import Split
from probelauf.running.events import RunEvent


@dataclass(frozen=True)
class OptimizationStarted:
    """The environment is set up and the optimization begins.

    Attributes:
        optimization_id (str): The optimization, also its folder name.
        config (str): The agent config it starts from.
        benchmark (str): The benchmark it runs on.
        train (int): Scenarios in the training set.
        test (int): Scenarios in the test set.
        rounds (int): Candidates it tries at most.
        k (int): Repeats per scenario.
    """

    optimization_id: str
    config: str
    benchmark: str
    train: int
    test: int
    rounds: int
    k: int


@dataclass(frozen=True)
class EvaluationStarted:
    """A config is about to run on one scenario set.

    Attributes:
        label (str): What runs, e.g. ``"baseline"`` or ``"round 2"``.
        split (Split): The scenario set.
    """

    label: str
    split: Split


@dataclass(frozen=True)
class Proposing:
    """The optimizer is asked for the candidate of a round.

    Attributes:
        round (int): 1-based round number.
    """

    round: int


@dataclass(frozen=True)
class RoundFinished:
    """A round's candidate was measured, or skipped because its proposal was unusable.

    Attributes:
        round (int): 1-based round number.
        accepted (bool): The candidate is the new best.
        reason (str): Why it was kept or not.
        success_rate (float | None): The candidate's success rate on the training set,
            ``None`` if it wasn't run or had no valid results.
        best_success_rate (float | None): The best success rate before this round.
    """

    round: int
    accepted: bool
    reason: str
    success_rate: float | None
    best_success_rate: float | None


type OptimizeEvent = OptimizationStarted | EvaluationStarted | Proposing | RoundFinished | RunEvent
"""Any event an optimization reports."""

type OptimizeListener = Callable[[OptimizeEvent], None]
"""Receives each :data:`OptimizeEvent`."""
