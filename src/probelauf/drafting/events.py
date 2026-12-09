"""Progress events of drafting: what :func:`~probelauf.drafting.pipeline.draft_traces` reports.

A listener receives each event as it happens. The CLI renders them; tests and scripts can
collect them. A failing environment teardown arrives as a
:class:`~probelauf.running.events.Notice`, as in a run.
"""

from collections.abc import Callable
from dataclasses import dataclass

from probelauf.drafting.review import ValidationStatus
from probelauf.running.events import Notice


@dataclass(frozen=True)
class DraftingStarted:
    """The environment is set up and drafting begins.

    Attributes:
        traces (int): Traces that will be drafted.
        max_attempts (int): Drafter attempts per trace at most.
    """

    traces: int
    max_attempts: int


@dataclass(frozen=True)
class TraceStarted:
    """Drafting one trace begins.

    Attributes:
        index (int): 1-based position among the traces being drafted.
        trace_id (str): The trace.
        turn (int | None): The turn under test, ``None`` if the drafter picks it.
        rating (str): The feedback the cut follows, ``positive`` or ``negative``.
    """

    index: int
    trace_id: str
    turn: int | None
    rating: str


@dataclass(frozen=True)
class AttemptRejected:
    """A drafter attempt was rejected; the error goes back to the drafter.

    Attributes:
        trace_id (str): The trace.
        attempt (int): 1-based attempt number.
        error (str): Why it was rejected.
    """

    trace_id: str
    attempt: int
    error: str


@dataclass(frozen=True)
class DraftValidating:
    """A draft is being run against the policy config.

    Attributes:
        trace_id (str): The trace.
        config (str): The policy config's name.
    """

    trace_id: str
    config: str


@dataclass(frozen=True)
class DraftWritten:
    """A draft and its review file were written.

    Attributes:
        trace_id (str): The trace.
        draft_id (str): The draft's scenario id, also its file name.
        attempts (int): Drafter attempts it took; 0 if the recorded calls were enough.
        validation (ValidationStatus): How the policy config's agent did on it.
        duration_s (float): Seconds spent on the trace.
    """

    trace_id: str
    draft_id: str
    attempts: int
    validation: ValidationStatus
    duration_s: float


@dataclass(frozen=True)
class TraceFailed:
    """No attempt gave a valid draft.

    Attributes:
        trace_id (str): The trace.
        attempts (int): Drafter attempts made.
        error (str): The last error.
        duration_s (float): Seconds spent on the trace.
    """

    trace_id: str
    attempts: int
    error: str
    duration_s: float


type DraftEvent = (
    DraftingStarted
    | TraceStarted
    | AttemptRejected
    | DraftValidating
    | DraftWritten
    | TraceFailed
    | Notice
)
"""Everything :func:`~probelauf.drafting.pipeline.draft_traces` reports."""

type DraftListener = Callable[[DraftEvent], None]
"""Receives each event of a drafting run as it happens."""
