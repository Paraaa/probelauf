"""One tool call with its outcome, the same shape wherever tool calls appear.

The agent's turns (:class:`~probelauf.adapters.AgentTurn`), the scenario history
(:class:`~probelauf.scenario.HistoryMessage`), production traces
(:class:`~probelauf.trace.TraceTurn`) and the stored transcripts all use :class:`ToolCall`.
"""

from typing import Any

from probelauf._model import Model

ToolArgs = dict[str, Any]
"""Arguments of a tool call. Their shape depends on the tool's input schema."""


class ToolCall(Model):
    """One tool call and what it returned.

    Attributes:
        name (str): Tool name.
        args (ToolArgs): Arguments as sent.
        result (Any): JSON-serializable tool result, ``None`` on error.
        error (str | None): Error message if the call failed.
    """

    name: str
    args: ToolArgs = {}
    result: Any = None
    error: str | None = None
