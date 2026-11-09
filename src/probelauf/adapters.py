"""Interfaces a system under test implements."""

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from probelauf.scenario import HistoryMessage, Scenario

Snapshot = dict[str, list[dict[str, Any]]]
"""Table name -> rows. Volatile fields (generated ids, real timestamps) are excluded."""


@dataclass(frozen=True)
class McpServer:
    """An MCP server the agent under test connects to.

    Attributes:
        name (str): Short identifier, e.g. ``"invoicing"``.
        url (str): Streamable HTTP endpoint, e.g. ``http://127.0.0.1:8765/mcp``.
    """

    name: str
    url: str


@dataclass
class ToolCall:
    """One tool call the agent made during :meth:`AgentUnderTest.send`.

    Attributes:
        name (str): Tool name.
        args (dict[str, Any]): Arguments as sent by the agent.
        result (Any): JSON-serializable tool result, ``None`` on error.
        error (str | None): Error message if the tool call failed.
    """

    name: str
    args: dict[str, Any]
    result: Any = None
    error: str | None = None


@dataclass
class AgentTurn:
    """The outcome of one :meth:`AgentUnderTest.send` call.

    Attributes:
        reply (str): The agent's final text reply.
        tool_calls (list[ToolCall]): Every :class:`ToolCall`, in call order.
    """

    reply: str
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def steps(self) -> int:
        """int: Number of tool calls, compared against ``max_steps``."""
        return len(self.tool_calls)


@runtime_checkable
class AgentUnderTest(Protocol):
    """Adapter around the agent being tested. Implement :meth:`send`."""

    def send(
        self,
        message: str,
        mcp_servers: list[McpServer],
        max_steps: int,
        history: list[HistoryMessage],
    ) -> AgentTurn:
        """Answer one user message from a fresh context, after the given conversation.

        Starts from ``history`` as if those messages had been exchanged, then runs the tool
        loop for ``message`` until the agent gives a final reply or has made ``max_steps``
        tool calls. Nothing carries over between calls.

        Args:
            message (str): The user message under test.
            mcp_servers (list[McpServer]): Servers to connect to, from
                :meth:`Environment.mcp_servers`.
            max_steps (int): Maximum number of tool calls for this message.
            history (list[HistoryMessage]): Earlier messages, text only, oldest first. Empty
                for a single-turn scenario.

        Returns:
            AgentTurn: The final reply and all tool calls, see :class:`AgentTurn`.
        """
        ...


@runtime_checkable
class Environment(Protocol):
    """Adapter around the system under test: its servers, state and clock.

    Lifecycle per run: :meth:`setup` once, then :meth:`reset` and :meth:`snapshot` per
    scenario, then :meth:`teardown`.
    """

    def version(self) -> str:
        """Return the version of the system under test.

        Returns:
            str: Free-form version, e.g. a git sha, tag or schema hash.
        """
        ...

    def setup(self) -> None:
        """Start servers. Called once per run."""
        ...

    def reset(self, scenario: Scenario) -> None:
        """Clear state, seed the scenario's fixtures and freeze the clock.

        Args:
            scenario (Scenario): Provides :attr:`~probelauf.scenario.Scenario.fixtures`
                and :attr:`~probelauf.scenario.Scenario.clock`.
        """
        ...

    def mcp_servers(self) -> list[McpServer]:
        """Return the endpoints the agent connects to.

        Returns:
            list[McpServer]: One :class:`McpServer` per server. Valid after :meth:`setup`.
        """
        ...

    def snapshot(self) -> Snapshot:
        """Read the current state for grading.

        Returns:
            Snapshot: Table name to rows, without volatile fields, see :data:`Snapshot`.
        """
        ...

    def teardown(self) -> None:
        """Stop servers. Must be safe to call more than once."""
        ...
