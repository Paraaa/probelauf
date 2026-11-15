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
            history (list[HistoryMessage]): Earlier messages, oldest first. Empty for a
                single-turn scenario. Assistant messages may carry
                :attr:`~probelauf.scenario.HistoryMessage.tool_calls`: pass them to the
                agent as calls it made before that message, with their results, in the
                agent's own message format.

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


@dataclass(frozen=True)
class ToolSpec:
    """A tool the agent can call, as the drafter sees it.

    Attributes:
        name (str): Tool name.
        description (str): The description the agent reads.
        input_schema (dict[str, Any]): JSON schema of the arguments.
        read_only (bool | None): Whether the tool leaves the state unchanged, if known.
    """

    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    read_only: bool | None = None


@dataclass(frozen=True)
class EnvironmentDescription:
    """What a drafter needs to know to write fixtures and reference calls.

    Attributes:
        tools (list[ToolSpec]): Every tool of every MCP server.
        tables (dict[str, list[str]]): Fixture table name to its columns.
        notes (str): Anything else, e.g. how snapshot rows differ from fixture rows.
    """

    tools: list[ToolSpec]
    tables: dict[str, list[str]]
    notes: str = ""


@runtime_checkable
class DraftingEnvironment(Environment, Protocol):
    """An :class:`Environment` that can also describe itself and call its tools directly.

    Needed for drafting scenarios from traces, not for running them.
    """

    def describe(self) -> EnvironmentDescription:
        """Describe the tools and fixture tables. Valid after :meth:`setup`.

        Returns:
            EnvironmentDescription: See :class:`EnvironmentDescription`.
        """
        ...

    def call_tool(self, name: str, args: dict[str, Any]) -> ToolCall:
        """Call one tool against the current state, as the agent would.

        Args:
            name (str): Tool name.
            args (dict[str, Any]): Arguments.

        Returns:
            ToolCall: The call with its result, or with ``error`` set if the tool reported
            an error. Raise only for infrastructure failures.
        """
        ...
