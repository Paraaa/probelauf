"""Interfaces a system under test implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from probelauf.scenario import Scenario

Snapshot = dict[str, list[dict[str, Any]]]
"""Table name -> rows. Volatile fields (generated ids, real timestamps) are excluded."""


@dataclass(frozen=True)
class McpServer:
    name: str
    url: str
    """Streamable HTTP endpoint, e.g. ``http://127.0.0.1:8765/mcp``."""


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    result: Any = None
    """JSON-serializable tool result."""
    error: str | None = None


@dataclass
class AgentTurn:
    reply: str
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def steps(self) -> int:
        return len(self.tool_calls)


@runtime_checkable
class AgentUnderTest(Protocol):
    def send(self, message: str, mcp_servers: list[McpServer], max_steps: int) -> AgentTurn:
        """Run one full conversation.

        Starts from a fresh context and runs the tool loop until the agent gives a final
        reply or has made ``max_steps`` tool calls.
        """
        ...


@runtime_checkable
class Environment(Protocol):
    def version(self) -> str:
        """Free-form version of the system under test: git sha, tag or schema hash."""
        ...

    def setup(self) -> None:
        """Start servers. Called once per run."""
        ...

    def reset(self, scenario: Scenario) -> None:
        """Clear state, seed the scenario's fixtures and freeze the clock."""
        ...

    def mcp_servers(self) -> list[McpServer]: ...

    def snapshot(self) -> Snapshot: ...

    def teardown(self) -> None:
        """Stop servers. Must be safe to call more than once."""
        ...
