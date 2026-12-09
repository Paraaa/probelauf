"""Fake adapters for core tests. No servers, no LLM."""

import copy
import json
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from probelauf.core.adapters import (
    AgentTurn,
    EnvironmentDescription,
    McpServer,
    Snapshot,
    ToolCall,
    ToolSpec,
)
from probelauf.core.scenario import Fixtures, HistoryMessage, Scenario
from probelauf.drafting.trace import parse_trace
from probelauf.llm import ChatMessage

type ScriptEntry = AgentTurn | Callable[[FakeEnvironment], AgentTurn]
"""A fixed :class:`~probelauf.core.adapters.AgentTurn`, or a function that builds one."""


class FakeEnvironment:
    """In-memory :class:`~probelauf.core.adapters.Environment`: table name to rows, plus a clock.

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
    """Scripted :class:`~probelauf.core.adapters.AgentUnderTest` keyed by opening message.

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
            calls = [ToolCall(name=name, args={}) for name in self.default_tool_calls]
            return AgentTurn(reply=self.default, tool_calls=calls)
        if isinstance(entry, AgentTurn):
            return copy.deepcopy(entry)
        if self.env is None:
            raise RuntimeError("callable script entries need an env")
        return entry(self.env)


class FakeExtractor:
    """:class:`~probelauf.running.extract.FactExtractor` that returns fixed facts.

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
    """:class:`~probelauf.drafting.trace.TraceSource` that yields the items it was given.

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


FAKE_TRACES_VAR = "PROBELAUF_TEST_TRACES"
"""Environment variable with a JSON file of traces for :func:`make_trace_source`."""


def make_trace_source() -> FakeTraceSource:
    """Return a :class:`FakeTraceSource`. Referenced as ``fakes:make_trace_source``.

    Returns:
        FakeTraceSource: With the traces from the JSON list in ``$PROBELAUF_TEST_TRACES``,
        or empty if it isn't set.
    """
    path = os.environ.get(FAKE_TRACES_VAR)
    if not path:
        return FakeTraceSource()
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return FakeTraceSource([parse_trace(item, path) for item in data])


class FakeDraftingEnvironment(FakeEnvironment):
    """:class:`FakeEnvironment` with a tiny invoicing tool set, for drafting tests.

    Tools: ``get_invoices(customer_id)``, ``mark_invoice_paid(invoice_id)`` and
    ``send_reminder(invoice_id)``, which adds an ``outbox`` row without an id.

    Attributes:
        tool_calls (list[str]): Names of the tools called, in order.
    """

    def __init__(self) -> None:
        """Create an empty environment."""
        super().__init__()
        self.tool_calls: list[str] = []

    def describe(self) -> EnvironmentDescription:
        """Return the three tools and the ``customers``, ``invoices`` and ``outbox`` tables."""
        return EnvironmentDescription(
            tools=[
                ToolSpec("get_invoices", "List a customer's invoices.", read_only=True),
                ToolSpec("mark_invoice_paid", "Mark an invoice as paid.", read_only=False),
                ToolSpec("send_reminder", "Send a payment reminder.", read_only=False),
            ],
            tables={
                "customers": ["id", "name"],
                "invoices": ["id", "customer_id", "date", "status"],
                "outbox": ["invoice_id"],
            },
            notes="fake",
        )

    def call_tool(self, name: str, args: dict[str, Any]) -> ToolCall:
        """Run one of the fake tools on :attr:`tables`.

        Args:
            name (str): Tool name.
            args (dict[str, Any]): Arguments.

        Returns:
            ToolCall: With the result, or ``error`` set for unknown tools, customers or
            invoices.
        """
        self.tool_calls.append(name)
        invoices = self.tables.get("invoices", [])
        if name == "get_invoices":
            customer = args.get("customer_id")
            if not any(c["id"] == customer for c in self.tables.get("customers", [])):
                return ToolCall(name=name, args=args, error=f"customer {customer} not found")
            return ToolCall(
                name=name,
                args=args,
                result=[dict(i) for i in invoices if i["customer_id"] == customer],
            )
        invoice = next((i for i in invoices if i["id"] == args.get("invoice_id")), None)
        if name not in ("mark_invoice_paid", "send_reminder"):
            return ToolCall(name=name, args=args, error=f"unknown tool {name}")
        if invoice is None:
            return ToolCall(
                name=name, args=args, error=f"invoice {args.get('invoice_id')} not found"
            )
        if name == "mark_invoice_paid":
            invoice["status"] = "paid"
            return ToolCall(name=name, args=args, result=dict(invoice))
        self.tables.setdefault("outbox", []).append({"invoice_id": invoice["id"]})
        return ToolCall(name=name, args=args, result={"sent": True})


class FakeDraftModel:
    """:class:`~probelauf.drafting.draft.DraftModel` that returns scripted replies in order.

    Attributes:
        replies (list[str]): Returned one per call; the last one repeats.
        calls (list[list[dict[str, str]]]): The messages of every call.
    """

    def __init__(self, replies: list[Any]) -> None:
        """Create the model.

        Args:
            replies (list[Any]): Strings are returned as is, anything else as JSON.
        """
        self.replies = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        self.calls: list[list[dict[str, str]]] = []

    @property
    def model(self) -> str:
        """str: Always ``"fake-drafter"``."""
        return "fake-drafter"

    def complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        """Record the messages as dicts and return the next reply."""
        self.calls.append([m.model_dump() for m in messages])
        return self.replies[min(len(self.calls), len(self.replies)) - 1]


def make_drafting_environment() -> FakeDraftingEnvironment:
    """Return a new :class:`FakeDraftingEnvironment`.

    Referenced as ``fakes:make_drafting_environment``.
    """
    return FakeDraftingEnvironment()


FIXTURES_FROM_HOOK: Fixtures = {
    "customers": [{"id": "C-1", "name": "Mark Weber"}],
    "invoices": [
        {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
        {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
    ],
}
"""What :class:`FakeFixtureBuildingEnvironment` returns, whatever the calls."""


class FakeFixtureBuildingEnvironment(FakeDraftingEnvironment):
    """:class:`FakeDraftingEnvironment` that builds fixtures from tool calls itself.

    Attributes:
        received (list[list[str]]): Names of the calls passed to each
            :meth:`fixtures_from_calls`.
    """

    def __init__(self) -> None:
        """Create an empty environment."""
        super().__init__()
        self.received: list[list[str]] = []

    def fixtures_from_calls(self, calls: list[ToolCall]) -> Fixtures | None:
        """Return :data:`FIXTURES_FROM_HOOK` and record the call names.

        Args:
            calls (list[ToolCall]): Recorded calls before the turn under test.

        Returns:
            Fixtures | None: Always :data:`FIXTURES_FROM_HOOK`.
        """
        self.received.append([c.name for c in calls])
        return FIXTURES_FROM_HOOK


def make_fixture_building_environment() -> FakeFixtureBuildingEnvironment:
    """Return a new :class:`FakeFixtureBuildingEnvironment`.

    Referenced as ``fakes:make_fixture_building_environment``.
    """
    return FakeFixtureBuildingEnvironment()
