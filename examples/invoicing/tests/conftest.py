"""Fixtures for the invoicing tests.

A real server subprocess, a seeded database and an OpenAI stub.
"""

import asyncio
import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp_types import CallToolResult, TextContent, Tool
from openai.types.chat import ChatCompletion

from invoicing_example import db
from invoicing_example.server import start_in_background

FIXTURES: dict[str, list[dict[str, Any]]] = {
    "customers": [
        {"id": "C-1", "name": "Mark Weber", "email": "mark@example.com"},
        {"id": "C-2", "name": "Anna Schmidt", "email": "anna@example.com"},
    ],
    "invoices": [
        {"id": "INV-1", "customer_id": "C-1", "date": "2026-06-30", "status": "open"},
        {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-01", "status": "paid",
         "paid_at": "2026-07-05T10:00:00Z"},
        {"id": "INV-3", "customer_id": "C-1", "date": "2026-08-15", "status": "open"},
        {"id": "INV-4", "customer_id": "C-1", "date": "2026-09-30", "status": "cancelled"},
        {"id": "INV-5", "customer_id": "C-1", "date": "2026-10-01", "status": "open"},
        {"id": "INV-6", "customer_id": "C-2", "date": "2026-08-01", "status": "open"},
    ],
}  # fmt: skip
"""Start state for every server test. INV-1 and INV-5 sit just outside Q3 2026."""

CLOCK = "2026-10-14T09:30:00Z"
"""Frozen clock for every server test."""


@dataclass(frozen=True)
class RunningServer:
    """A running ``invoicing-server`` subprocess.

    Attributes:
        url (str): Streamable HTTP endpoint.
        db_path (Path): The server's SQLite file.
    """

    url: str
    db_path: Path

    def call(self, tool: str, **args: Any) -> CallToolResult:
        """Call a tool through a fresh MCP client session.

        Args:
            tool (str): Tool name.
            **args (Any): Tool arguments.

        Returns:
            CallToolResult: The raw result, including ``is_error``.
        """

        async def go() -> CallToolResult:
            async with Client(self.url) as client:
                return await client.call_tool(tool, args)

        return asyncio.run(go())

    def data(self, tool: str, **args: Any) -> Any:
        """Call a tool that must succeed and return its structured result.

        Args:
            tool (str): Tool name.
            **args (Any): Tool arguments.

        Returns:
            Any: ``structured_content``, with the ``{"result": ...}`` wrapper that the SDK
            adds around non-object return values removed.
        """
        result = self.call(tool, **args)
        assert not result.is_error, result.content
        content = result.structured_content
        assert content is not None
        return content["result"] if set(content) == {"result"} else content

    def tools(self) -> list[Tool]:
        """List the server's tools.

        Returns:
            list[Tool]: Tool definitions with descriptions and annotations.
        """

        async def go() -> list[Tool]:
            async with Client(self.url) as client:
                return (await client.list_tools()).tools

        return asyncio.run(go())


@pytest.fixture(scope="module")
def running_server() -> Iterator[RunningServer]:
    """Start one server per test module. Tests reset its database in place."""
    started = start_in_background()
    try:
        yield RunningServer(url=started.url, db_path=started.db_path)
    finally:
        started.stop()


@pytest.fixture
def server(running_server: RunningServer) -> RunningServer:
    """The running server, reset to :data:`FIXTURES` and :data:`CLOCK`."""
    conn = db.connect(running_server.db_path)
    try:
        db.clear(conn)
        db.seed(conn, FIXTURES)
        db.set_clock(conn, CLOCK)
    finally:
        conn.close()
    return running_server


@pytest.fixture
def conn(server: RunningServer) -> Iterator[sqlite3.Connection]:
    """A direct connection to the seeded server database, for checking state."""
    c = db.connect(server.db_path)
    try:
        yield c
    finally:
        c.close()


# --- OpenAI stub ----------------------------------------------------------------------


def result_text(result: CallToolResult) -> str:
    """Return the text parts of a tool result, joined by newlines.

    Args:
        result (CallToolResult): From :meth:`RunningServer.call`.

    Returns:
        str: The text; empty if the result has no text content.
    """
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def completion(
    content: str | None = None, *calls: tuple[str, Any], usage: tuple[int, int] | None = None
) -> ChatCompletion:
    """Build a chat completion with optional text and ``(tool name, args)`` tool calls.

    ``args`` may be a dict (sent as JSON) or a raw string (sent as is). ``usage`` is
    ``(prompt tokens, completion tokens)``; without it the completion reports no usage.
    """
    tool_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {"name": name, "arguments": a if isinstance(a, str) else json.dumps(a)},
        }
        for i, (name, a) in enumerate(calls)
    ]
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    extra: dict[str, Any] = {}
    if usage is not None:
        extra["usage"] = {
            "prompt_tokens": usage[0],
            "completion_tokens": usage[1],
            "total_tokens": sum(usage),
        }
    return ChatCompletion.model_validate(
        {
            **extra,
            "id": "stub",
            "object": "chat.completion",
            "created": 0,
            "model": "stub-model",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if tool_calls else "stop",
                }
            ],
        }
    )


class StubOpenAI:
    """Stands in for :class:`openai.AsyncOpenAI`; answers from a responder function.

    Attributes:
        requests (list[dict[str, Any]]): Keyword arguments of every ``create`` call, with
            ``messages`` copied at call time.
    """

    def __init__(self, respond: Callable[[int, dict[str, Any]], ChatCompletion]) -> None:
        """Create the stub.

        Args:
            respond (Callable[[int, dict[str, Any]], ChatCompletion]): Called with the
                request index and the request kwargs; returns the completion.
        """
        self.requests: list[dict[str, Any]] = []
        self.chat = self
        self.completions = self
        self._respond = respond

    async def create(self, **kwargs: Any) -> ChatCompletion:
        """Record the request and return the responder's completion."""
        kwargs["messages"] = [dict(m) for m in kwargs["messages"]]
        self.requests.append(kwargs)
        return self._respond(len(self.requests) - 1, kwargs)
