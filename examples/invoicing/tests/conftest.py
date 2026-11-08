"""Fixtures for the invoicing tests: a real server subprocess and a seeded database."""

import asyncio
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp_types import CallToolResult, Tool

from invoicing_example import db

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


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_listening(proc: subprocess.Popen[bytes], port: int, timeout: float = 15.0) -> None:
    """Poll the port until the server accepts connections; fail if the process exits."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"invoicing-server exited with code {proc.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError(f"invoicing-server not reachable on port {port}")


@pytest.fixture(scope="module")
def running_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RunningServer]:
    """Start one server per test module. Tests reset its database in place."""
    db_path = tmp_path_factory.mktemp("invoicing") / "invoicing.db"
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "invoicing_example.server",
            "--db",
            str(db_path),
            "--port",
            str(port),
        ]
    )
    try:
        _wait_until_listening(proc, port)
        yield RunningServer(url=f"http://127.0.0.1:{port}/mcp", db_path=db_path)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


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
