"""Errors of the running stage: starting a run, single attempts and fact extraction."""

from probelauf.exceptions import ProbelaufError


class RunError(ProbelaufError):
    """A run couldn't start, e.g. because no scenario matches the filter."""


class SetupError(RunError):
    """The environment's ``setup()`` raised, so the run couldn't start."""


class ExtractionError(ProbelaufError):
    """The extractor isn't configured, can't be reached, or returned invalid output twice."""


class AttemptError(ProbelaufError):
    """Base class of the errors that end a single attempt.

    These are never raised out of a run. The runner records them in the attempt's result with
    status ``error``: the class name as :attr:`~probelauf.project.store.Result.error_type` and
    the message as :attr:`~probelauf.project.store.Result.error`. An error never counts as an
    agent failure; its class says whether the environment, the agent adapter or grading raised.
    """


class ResetError(AttemptError):
    """The environment's ``reset()`` raised."""


class SnapshotError(AttemptError):
    """The environment's ``snapshot()`` raised, before or after the agent's turn."""


class AgentError(AttemptError):
    """The agent's ``send()`` raised.

    This may be a bug in the agent or a failing model server; the adapter can't reliably tell
    them apart, so it never counts as an agent failure. The message names the cause.
    """


class GradingError(AttemptError):
    """Grading raised, e.g. because the fact extractor failed."""
