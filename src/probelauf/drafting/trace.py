"""Traces: recorded conversations of an agent in production, the raw material for drafting.

Probelauf knows only :class:`Trace`. A project whose export writes it as JSON, one file per
trace, sets ``[draft] traces_dir`` and is read by :class:`JsonTraceSource`. Any other format
needs a :class:`TraceSource`, written by the user and wired in ``probelauf.toml``.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, Self, cast, runtime_checkable

from pydantic import AwareDatetime, Field, ValidationError, model_validator

from probelauf._model import Model
from probelauf.core.toolcall import ToolCall
from probelauf.drafting.exceptions import TraceError

Rating = Literal["positive", "negative"]
"""User feedback on a whole trace or one assistant turn."""


class Feedback(Model):
    """User feedback, e.g. a thumbs up or down.

    Attributes:
        rating (Rating): ``positive`` or ``negative``.
        comment (str | None): Free text the user gave with it.
    """

    rating: Rating
    comment: str | None = None


class TraceTurn(Model):
    """One message of a trace.

    Attributes:
        role (Literal["user", "assistant"]): Who wrote it.
        content (str): The message text.
        tool_calls (list[ToolCall]): Tool calls the agent made before this reply, in order.
            Assistant turns only.
        feedback (Feedback | None): Feedback on this reply. Assistant turns only.
    """

    role: Literal["user", "assistant"]
    content: str
    tool_calls: list[ToolCall] = []
    feedback: Feedback | None = None

    @model_validator(mode="after")
    def _assistant_only_fields(self) -> Self:
        if self.role == "user" and (self.tool_calls or self.feedback):
            raise ValueError("user turns can't have tool_calls or feedback")
        if any(not c.name for c in self.tool_calls):
            raise ValueError("every tool call needs a name")
        return self


class Trace(Model):
    """A recorded conversation.

    Attributes:
        id (str): Stable id from the production system.
        timestamp (datetime): When the conversation started. Timezone-aware; it becomes the
            frozen clock of scenarios drafted from it.
        consent (bool): Whether the user agreed that the trace may be used for testing. A
            safety net: sources should leave such traces out, and Probelauf skips any that
            still arrive.
        turns (list[TraceTurn]): The messages, oldest first. Starts with a user turn and has
            at least one assistant turn.
        feedback (Feedback | None): Feedback on the conversation as a whole.
        metadata (dict[str, Any]): Anything else the source wants to keep, e.g. a channel.
    """

    id: str = Field(min_length=1)
    timestamp: AwareDatetime
    consent: bool
    turns: list[TraceTurn] = Field(min_length=1)
    feedback: Feedback | None = None
    metadata: dict[str, Any] = {}

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.turns[0].role != "user":
            raise ValueError("a trace starts with a user turn")
        if not any(t.role == "assistant" for t in self.turns):
            raise ValueError("a trace needs at least one assistant turn")
        return self

    @property
    def has_feedback(self) -> bool:
        """bool: Whether the trace or any of its turns has feedback."""
        return self.feedback is not None or any(t.feedback for t in self.turns)


@runtime_checkable
class TraceSource(Protocol):
    """Adapter that reads traces from the production system. Implement :meth:`traces`."""

    def traces(self) -> Iterable[Trace]:
        """Yield the traces that may be used for testing.

        Convert the production format to :class:`Trace` here. Leave out traces without the
        user's consent as early as possible, e.g. in the database query, so their data isn't
        processed at all. Set ``consent`` from the production data anyway: Probelauf skips
        and counts any trace without it as a safety net.

        Returns:
            Iterable[Trace]: The traces, in any order.
        """
        ...


class JsonTraceSource:
    """:class:`TraceSource` for Probelauf's own trace format: one JSON file per trace.

    Reads every ``*.json`` file directly in a directory, in file name order. Each holds one
    :class:`Trace`, as described by the published schema ``/schema/trace.json``. Used when
    ``[draft] traces_dir`` is set.

    Attributes:
        directory (Path): The directory with the trace files.
    """

    def __init__(self, directory: Path) -> None:
        """Create a source for a directory. Nothing is read before :meth:`traces`.

        Args:
            directory (Path): The directory with the trace files.
        """
        self.directory = directory

    def files(self) -> list[Path]:
        """Return the trace files, sorted by name.

        Returns:
            list[Path]: Every ``*.json`` file directly in :attr:`directory`.

        Raises:
            TraceError: The directory doesn't exist.
        """
        if not self.directory.is_dir():
            raise TraceError(f"traces_dir {self.directory} is not a directory")
        return sorted(p for p in self.directory.glob("*.json") if p.is_file())

    def traces(self) -> Iterable[Trace]:
        """Yield one :class:`Trace` per file, in file name order.

        Returns:
            Iterable[Trace]: The traces, including those without consent, which
            :func:`load_traces` skips.

        Raises:
            TraceError: The directory doesn't exist, or a file isn't valid JSON or isn't a
                valid trace. The message names the file.
        """
        return [read_trace_file(path) for path in self.files()]


def read_trace_file(path: Path) -> Trace:
    """Read one trace from a JSON file in Probelauf's trace format.

    Args:
        path (Path): The file.

    Returns:
        Trace: The validated :class:`Trace`.

    Raises:
        TraceError: The file can't be read, isn't valid JSON or isn't a valid trace.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        raise TraceError(f"{path}: {e}") from e
    except json.JSONDecodeError as e:
        raise TraceError(f"{path}: invalid JSON: {e}") from e
    return parse_trace(data, str(path))


@dataclass(frozen=True)
class TraceLoad:
    """The result of :func:`load_traces`.

    Attributes:
        traces (list[Trace]): Traces with consent, in source order.
        skipped_no_consent (int): Traces left out because ``consent`` is false. Should be
            0 when the source filters them itself.
    """

    traces: list[Trace]
    skipped_no_consent: int


def load_traces(source: TraceSource) -> TraceLoad:
    """Read all traces from a source and keep those with consent.

    Args:
        source (TraceSource): The configured source.

    Returns:
        TraceLoad: The usable traces and the number skipped, see :class:`TraceLoad`.

    Raises:
        TraceError: The source yields something that isn't a :class:`Trace`, or two traces
            share an id.
    """
    traces: list[Trace] = []
    seen: set[str] = set()
    skipped = 0
    items = cast(Iterable[object], source.traces())  # user code: check what it yields
    for i, item in enumerate(items):
        if not isinstance(item, Trace):
            raise TraceError(
                f"trace source yielded {type(item).__name__} at position {i}, expected Trace"
            )
        if item.id in seen:
            raise TraceError(f"trace id {item.id!r} appears twice")
        seen.add(item.id)
        if item.consent:
            traces.append(item)
        else:
            skipped += 1
    return TraceLoad(traces=traces, skipped_no_consent=skipped)


def parse_trace(data: Any, where: str) -> Trace:
    """Validate one trace from parsed JSON or YAML, for use in trace sources.

    Args:
        data (Any): The parsed data.
        where (str): Named in the error, e.g. a file path.

    Returns:
        Trace: The validated :class:`Trace`.

    Raises:
        TraceError: The data isn't a valid trace.
    """
    try:
        return Trace.model_validate(data)
    except ValidationError as e:
        raise TraceError(f"{where}: {e}") from e
