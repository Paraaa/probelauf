"""Fake adapters for core tests. No servers, no LLM."""

from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import datetime
from typing import Any

from probelauf.adapters import AgentTurn, McpServer, Snapshot
from probelauf.scenario import Scenario

ScriptEntry = AgentTurn | Callable[["FakeEnvironment"], AgentTurn]


class FakeEnvironment:
    """In-memory "database": table name -> rows, plus a frozen clock."""

    def __init__(self, version: str = "fake-1", fail_reset: bool = False) -> None:
        self._version = version
        self.fail_reset = fail_reset
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.clock: datetime | None = None
        self.calls: list[str] = []

    def version(self) -> str:
        return self._version

    def setup(self) -> None:
        self.calls.append("setup")

    def reset(self, scenario: Scenario) -> None:
        self.calls.append(f"reset:{scenario.id}")
        if self.fail_reset:
            raise RuntimeError("fake reset failure")
        self.tables = copy.deepcopy(scenario.fixtures)
        self.clock = scenario.clock

    def mcp_servers(self) -> list[McpServer]:
        return [McpServer("fake", "http://fake.invalid/mcp")]

    def snapshot(self) -> Snapshot:
        return copy.deepcopy(self.tables)

    def teardown(self) -> None:
        self.calls.append("teardown")


class FakeAgent:
    """Answers by opening message from a script.

    A script entry is either a fixed ``AgentTurn`` or a function that receives the
    environment (and may mutate ``env.tables``) and returns an ``AgentTurn``.
    """

    def __init__(
        self,
        script: dict[str, ScriptEntry] | None = None,
        env: FakeEnvironment | None = None,
        default: str = "I don't know.",
    ) -> None:
        self.script = script or {}
        self.env = env
        self.default = default
        self.received: list[tuple[str, int]] = []

    def send(self, message: str, mcp_servers: list[McpServer], max_steps: int) -> AgentTurn:
        self.received.append((message, max_steps))
        entry = self.script.get(message)
        if entry is None:
            return AgentTurn(reply=self.default)
        if callable(entry):
            if self.env is None:
                raise RuntimeError("callable script entries need an env")
            return entry(self.env)
        return copy.deepcopy(entry)


def make_environment() -> FakeEnvironment:
    return FakeEnvironment()


def make_agent(config: dict[str, Any]) -> FakeAgent:
    return FakeAgent(default=config.get("default_reply", "I don't know."))


def not_an_agent(config: dict[str, Any]) -> object:
    return object()


NOT_CALLABLE = 42
