"""Errors of the running stage: starting a run, single attempts and fact extraction."""

from typing import ClassVar, Literal

from probelauf.exceptions import ProbelaufError


class RunError(ProbelaufError):
    """A run couldn't start, e.g. because no scenario matches the filter."""


class SetupError(RunError):
    """The environment's ``setup()`` raised, so the run couldn't start."""


class ExtractionError(ProbelaufError):
    """The extractor isn't configured, can't be reached, or returned invalid output twice."""


class AttemptError(ProbelaufError):
    """Base class of the errors that end a single attempt.

    These are never raised out of a run. The runner records them in the attempt's result: the
    class name as :attr:`~probelauf.project.store.Result.error_type`, the message as
    :attr:`~probelauf.project.store.Result.error`, and :attr:`status` as its status.

    Attributes:
        status (Literal["env_error", "harness_error"]): The result status this error leads to.
            Neither counts as an agent failure.
    """

    status: ClassVar[Literal["env_error", "harness_error"]] = "harness_error"


class ResetError(AttemptError):
    """The environment's ``reset()`` raised."""

    status = "env_error"


class SnapshotError(AttemptError):
    """The environment's ``snapshot()`` raised, before or after the agent's turn."""

    status = "env_error"


class AgentError(AttemptError):
    """The agent's ``send()`` raised.

    This may be a bug in the agent or a failing model server; the adapter can't reliably tell
    them apart, so it never counts as an agent failure. The message names the cause.
    """

    status = "harness_error"


class GradingError(AttemptError):
    """Grading raised, e.g. because the fact extractor failed."""

    status = "harness_error"
