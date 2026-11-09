"""Fake adapters for core tests. No servers, no LLM."""

import copy
from collections.abc import Callable
from datetime import datetime
from typing import Any

from probelauf.adapters import AgentTurn, McpServer, Snapshot, ToolCall
from probelauf.scenario import HistoryMessage, Scenario

type ScriptEntry = AgentTurn | Callable[[FakeEnvironment], AgentTurn]
"""A fixed :class:`~probelauf.adapters.AgentTurn`, or a function that builds one."""


class FakeEnvironment:
    """In-memory :class:`~probelauf.adapters.Environment`: table name to rows, plus a clock.

    Attributes:
        fail_reset (bool): Make :meth:`reset` raise, to test error handling.
        tables (dict[str, list[dict[str, Any]]]): The current "database".
        clock (datetime | None): The frozen clock from the last :meth:`reset`.
        calls (list[str]): Lifecycle calls in order, e.g. ``["setup", "reset:<id>"]``.
    """

    def __init__(self, version: str = "fake-1", fail_reset: bool = False) -> None:
        """Create an empty environment.

        Args:
            version (str): Value returned by :meth:`version`.
            fail_reset (bool): Make :meth:`reset` raise :exc:`RuntimeError`.
        """
        self._version = version
        self.fail_reset = fail_reset
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.clock: datetime | None = None
        self.calls: list[str] = []

    def version(self) -> str:
        """Return the version passed to the constructor."""
        return self._version

    def setup(self) -> None:
        """Record the call."""
        self.calls.append("setup")

    def reset(self, scenario: Scenario) -> None:
        """Replace :attr:`tables` with the scenario's fixtures and set :attr:`clock`.

        Args:
            scenario (Scenario): Provides the fixtures and clock.

        Raises:
            RuntimeError: ``fail_reset`` is set.
        """
        self.calls.append(f"reset:{scenario.id}")
        if self.fail_reset:
            raise RuntimeError("fake reset failure")
        self.tables = copy.deepcopy(scenario.fixtures)
        self.clock = scenario.clock

    def mcp_servers(self) -> list[McpServer]:
        """Return one unreachable placeholder server."""
        return [McpServer("fake", "http://fake.invalid/mcp")]

    def snapshot(self) -> Snapshot:
        """Return a deep copy of :attr:`tables`."""
        return copy.deepcopy(self.tables)

    def teardown(self) -> None:
        """Record the call."""
        self.calls.append("teardown")


class FakeAgent:
    """Scripted :class:`~probelauf.adapters.AgentUnderTest` keyed by opening message.

    Attributes:
        script (dict[str, ScriptEntry]): Opening message to :data:`ScriptEntry`.
        env (FakeEnvironment | None): Passed to callable script entries, which may mutate
            ``env.tables``.
        default (str): Reply for messages that aren't in the script.
        default_tool_calls (list[str]): Tool names the default reply claims to have called.
        received (list[tuple[str, int]]): Every ``(message, max_steps)`` received.
        histories (list[list[HistoryMessage]]): The ``history`` of every call, in order.
    """

    def __init__(
        self,
        script: dict[str, ScriptEntry] | None = None,
        env: FakeEnvironment | None = None,
        default: str = "I don't know.",
        default_tool_calls: list[str] | None = None,
    ) -> None:
        """Create a scripted agent.

        Args:
            script (dict[str, ScriptEntry] | None): Opening message to :data:`ScriptEntry`.
            env (FakeEnvironment | None): Required if the script has callable entries.
            default (str): Reply for unscripted messages.
            default_tool_calls (list[str] | None): Tool names added to the default reply.
        """
        self.script = script or {}
        self.env = env
        self.default = default
        self.default_tool_calls = default_tool_calls or []
        self.received: list[tuple[str, int]] = []
        self.histories: list[list[HistoryMessage]] = []

    def send(
        self,
        message: str,
        mcp_servers: list[McpServer],
        max_steps: int,
        history: list[HistoryMessage],
    ) -> AgentTurn:
        """Look up ``message`` in the script and return its turn.

        Args:
            message (str): The message under test.
            mcp_servers (list[McpServer]): Ignored.
            max_steps (int): Recorded in :attr:`received`.
            history (list[HistoryMessage]): Recorded in :attr:`histories`.

        Returns:
            AgentTurn: The scripted turn, or a reply of :attr:`default` with no tool calls.

        Raises:
            RuntimeError: A callable entry was hit but no ``env`` is set.
        """
        self.received.append((message, max_steps))
        self.histories.append(list(history))
        entry = self.script.get(message)
        if entry is None:
            calls = [ToolCall(name, {}) for name in self.default_tool_calls]
            return AgentTurn(reply=self.default, tool_calls=calls)
        if callable(entry):
            if self.env is None:
                raise RuntimeError("callable script entries need an env")
            return entry(self.env)
        return copy.deepcopy(entry)


class FakeExtractor:
    """:class:`~probelauf.extract.FactExtractor` that returns fixed facts.

    Attributes:
        facts (dict[str, Any]): Returned by every :meth:`extract` call.
        calls (list[tuple[str, str, dict[str, Any]]]): Every ``(question, reply,
            answer_facts)`` received.
    """

    def __init__(self, facts: dict[str, Any] | None = None) -> None:
        """Create the extractor.

        Args:
            facts (dict[str, Any] | None): Facts to return. Defaults to the correct answer
                of ``tests/data/scenarios/example-001.yaml``.
        """
        self.facts = facts if facts is not None else {"unpaid": ["INV-1043"], "all_paid": False}
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    @property
    def model(self) -> str:
        """str: Always ``"fake-extractor"``."""
        return "fake-extractor"

    def extract(self, question: str, reply: str, answer_facts: dict[str, Any]) -> dict[str, Any]:
        """Record the call and return :attr:`facts`."""
        self.calls.append((question, reply, answer_facts))
        return dict(self.facts)


def make_environment() -> FakeEnvironment:
    """Return a new :class:`FakeEnvironment`. Referenced as ``fakes:make_environment``."""
    return FakeEnvironment()


def make_agent(config: dict[str, Any]) -> FakeAgent:
    """Return a :class:`FakeAgent`. Referenced as ``fakes:make_agent``.

    Args:
        config (dict[str, Any]): Agent config. ``default_reply`` sets the default reply,
            ``tool_calls`` (list of tool names) the tool calls it claims.

    Returns:
        FakeAgent: An agent with an empty script.
    """
    return FakeAgent(
        default=config.get("default_reply", "I don't know."),
        default_tool_calls=config.get("tool_calls"),
    )


def not_an_agent(config: dict[str, Any] | None = None) -> object:
    """Return an object that doesn't implement any protocol, to test factory validation."""
    return object()


NOT_CALLABLE = 42
"""A non-callable factory target, to test factory validation."""


class FakeTraceSource:
    """:class:`~probelauf.trace.TraceSource` that yields the items it was given.

    Attributes:
        items (list[Any]): Yielded as is, so tests can include invalid items.
    """

    def __init__(self, items: list[Any] | None = None) -> None:
        """Create the source.

        Args:
            items (list[Any] | None): What :meth:`traces` yields.
        """
        self.items = items or []

    def traces(self) -> list[Any]:
        """Return :attr:`items`."""
        return list(self.items)


def make_trace_source() -> FakeTraceSource:
    """Return an empty :class:`FakeTraceSource`. Referenced as ``fakes:make_trace_source``."""
    return FakeTraceSource()
