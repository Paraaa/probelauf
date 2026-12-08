"""Helpers for the ticketing tests: a server subprocess, test data and an OpenAI stub."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp import Client
from mcp_types import CallToolResult, TextContent
from openai.types.chat import ChatCompletion
from ticketing_example import db

ROWS = """
INSERT INTO customers VALUES
    ('CU-1', 'Nordlicht GmbH', 'it@nordlicht.example', 'business'),
    ('CU-2', 'Jana Berger', 'jana@example.com', 'basic');
INSERT INTO tickets VALUES
    ('T-1', 'CU-1', 'VPN drops', 'open', 'urgent', '2026-11-02T08:00:00+00:00',
     '2026-11-02T08:00:00+00:00'),
    ('T-2', 'CU-1', 'New laptop', 'solved', 'low', '2026-11-03T08:00:00+00:00',
     '2026-11-04T08:00:00+00:00'),
    ('T-3', 'CU-2', 'Old ticket', 'closed', 'normal', '2026-10-01T08:00:00+00:00',
     '2026-10-02T08:00:00+00:00');
INSERT INTO comments (ticket_id, author, body, public, created_at) VALUES
    ('T-1', 'customer', 'It drops every hour.', 1, '2026-11-02T08:00:00+00:00'),
    ('T-1', 'agent', 'Probably the firewall.', 0, '2026-11-02T09:00:00+00:00');
"""
"""Start state of every server test."""


@dataclass(frozen=True)
class Helpdesk:
    """A running ``ticketing-server`` subprocess with the file mail backend.

    Attributes:
        url (str): Streamable HTTP endpoint.
        db_path (Path): The server's SQLite file.
        mail_dir (Path): Where the server writes emails.
    """

    url: str
    db_path: Path
    mail_dir: Path

    def reset(self) -> None:
        """Empty the database and the mail folder, then insert :data:`ROWS`."""
        conn = db.connect(self.db_path)
        try:
            conn.executescript(
                "DELETE FROM comments; DELETE FROM tickets; DELETE FROM customers;"
                "DELETE FROM sqlite_sequence;" + ROWS
            )
        finally:
            conn.close()
        for mail in self.mail_dir.glob("*.json"):
            mail.unlink()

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
            Any: The structured result without the SDK's ``{"result": ...}`` wrapper.
        """
        result = self.call(tool, **args)
        assert not result.is_error, result.content
        content = result.structured_content
        assert content is not None
        return content["result"] if set(content) == {"result"} else content

    def mails(self) -> list[dict[str, str]]:
        """Return the emails the server wrote.

        Returns:
            list[dict[str, str]]: One dict per message file.
        """
        return [json.loads(p.read_text()) for p in sorted(self.mail_dir.glob("*.json"))]


def start_helpdesk(directory: Path) -> tuple[Helpdesk, subprocess.Popen[bytes]]:
    """Start a server on a free port in a subprocess and wait until it listens.

    Args:
        directory (Path): Holds the database and the mail folder.

    Returns:
        tuple[Helpdesk, subprocess.Popen[bytes]]: The server and its process.
    """
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    mail_dir = directory / "mail"
    mail_dir.mkdir()
    env = {**os.environ, "TICKETING_MAIL_BACKEND": "file", "TICKETING_MAIL_DIR": str(mail_dir)}
    db_path = directory / "helpdesk.db"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "ticketing_example.server",
            "--db",
            str(db_path),
            "--port",
            str(port),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    else:
        process.kill()
        raise RuntimeError("ticketing-server didn't start")
    return Helpdesk(f"http://127.0.0.1:{port}/mcp", db_path, mail_dir), process


def result_text(result: CallToolResult) -> str:
    """Return the text parts of a tool result, joined by newlines.

    Args:
        result (CallToolResult): From :meth:`Helpdesk.call`.

    Returns:
        str: The text.
    """
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def completion(content: str | None = None, *calls: tuple[str, dict[str, Any]]) -> ChatCompletion:
    """Build a chat completion with optional text and ``(tool name, args)`` tool calls."""
    tool_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }
        for i, (name, args) in enumerate(calls)
    ]
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return ChatCompletion.model_validate(
        {
            "id": "stub",
            "object": "chat.completion",
            "created": 0,
            "model": "stub-model",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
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
        requests (list[dict[str, Any]]): Keyword arguments of every ``create`` call.
    """

    def __init__(self, respond: Callable[[int, dict[str, Any]], ChatCompletion]) -> None:
        """Create the stub.

        Args:
            respond (Callable[[int, dict[str, Any]], ChatCompletion]): Gets the request
                index and kwargs, returns the completion.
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
