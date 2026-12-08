"""Probelauf adapters for the helpdesk, written by the probelauf-integrate skill.

The helpdesk has no test hooks, so the environment does the work itself:

- ``setup`` starts ``ticketing_example.server`` as a subprocess on a free port, with its own
  database and the ``file`` mail backend, so no email leaves the machine.
- ``reset`` empties the three tables and the mail folder and inserts the fixtures.
  Timestamps a fixture leaves out are set to the scenario's clock.
- ``snapshot`` leaves out what the system sets from the real clock or a counter
  (``tickets.updated_at``, ``comments.id``, ``comments.created_at``) and adds the sent
  emails as a ``mail`` table.

The agent's chat holds text only, so tool calls in a scenario's history are not passed on.
"""

import asyncio
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from mcp import Client
from mcp_types import CallToolResult, TextContent
from ticketing_example import db
from ticketing_example.agent import AgentConfig, SupportAgent

from probelauf import (
    AgentTurn,
    EnvironmentDescription,
    HistoryMessage,
    McpServer,
    Scenario,
    Snapshot,
    ToolArgs,
    ToolCall,
    ToolSpec,
    Usage,
)

TABLES = ("customers", "tickets", "comments")
"""Tables in foreign-key order: seeded in this order, emptied in reverse."""

VOLATILE = {"tickets": {"updated_at"}, "comments": {"id", "created_at"}}
"""Columns set from the real clock or a counter, left out of the snapshot."""

CLOCK_DEFAULTS = {"tickets": ("created_at", "updated_at"), "comments": ("created_at",)}
"""Timestamp columns a fixture may leave out; they get the scenario's clock."""

NOTES = """\
Timestamps a fixture leaves out are set to the scenario's clock. The snapshot leaves out \
tickets.updated_at, comments.id and comments.created_at, which the server sets from the \
real clock. A public comment sends an email to the ticket's customer: the snapshot has a \
`mail` table with one row per message (to, subject, body); it can't be seeded. \
Comments in fixtures need author (customer or agent), body and public (true or false)."""
"""What the drafter needs to know beyond the tool list."""


class TicketingEnvironmentError(RuntimeError):
    """The environment is used before ``setup``, the server doesn't start or a fixture is bad."""


class Environment:
    """The helpdesk server with its own database and mail folder."""

    def __init__(self) -> None:
        """Create the environment. Nothing starts before :meth:`setup`."""
        self._dir: Path | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._url = ""

    def version(self) -> str:
        """Return a hash of the helpdesk's source files.

        Returns:
            str: ``src-`` and the first 12 hex digits of the sha256 over every ``.py`` file
            of ``ticketing_example``.
        """
        package = Path(db.__file__).parent
        digest = hashlib.sha256()
        for path in sorted(package.glob("*.py")):
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
        return f"src-{digest.hexdigest()[:12]}"

    def setup(self) -> None:
        """Start the server on a free port and wait until it accepts connections.

        Raises:
            TicketingEnvironmentError: The server didn't start within 15 seconds.
        """
        self._dir = Path(tempfile.mkdtemp(prefix="probelauf-ticketing-"))
        self._mail_dir.mkdir()
        port = _free_port()
        env = {
            **os.environ,
            "TICKETING_MAIL_BACKEND": "file",
            "TICKETING_MAIL_DIR": str(self._mail_dir),
        }
        command = [sys.executable, "-m", "ticketing_example.server"]
        command += ["--db", str(self._db_path), "--port", str(port)]
        with (self._dir / "server.log").open("wb") as log:
            self._process = subprocess.Popen(command, env=env, stdout=log, stderr=log)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and self._process.poll() is None:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            except OSError:
                time.sleep(0.1)
                continue
            self._url = f"http://127.0.0.1:{port}/mcp"
            return
        tail = (self._dir / "server.log").read_text(errors="replace")[-2000:]
        self.teardown()
        raise TicketingEnvironmentError(f"ticketing-server didn't start:\n{tail}")

    def reset(self, scenario: Scenario) -> None:
        """Empty the tables and the mail folder, then insert the scenario's fixtures.

        Args:
            scenario (Scenario): Provides the fixtures and the clock.

        Raises:
            TicketingEnvironmentError: Not set up, or the fixtures name an unknown table or
                column, or break a constraint.
        """
        unknown = sorted(set(scenario.fixtures) - set(TABLES))
        if unknown:
            raise TicketingEnvironmentError(
                f"fixtures for unknown table(s): {', '.join(unknown)}; known: {', '.join(TABLES)}"
            )
        stamp = scenario.clock.isoformat(timespec="seconds")
        conn = db.connect(self._db_path)
        try:
            conn.execute("BEGIN")
            for table in reversed(TABLES):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
            for table in TABLES:
                columns = _columns(conn, table)
                for row in scenario.fixtures.get(table, []):
                    full = dict.fromkeys(CLOCK_DEFAULTS.get(table, ()), stamp) | dict(row)
                    extra = sorted(set(full) - columns)
                    if extra:
                        raise TicketingEnvironmentError(
                            f"unknown column(s) in {table}: {', '.join(extra)}"
                        )
                    names = ", ".join(full)
                    marks = ", ".join("?" for _ in full)
                    conn.execute(
                        f"INSERT INTO {table} ({names}) VALUES ({marks})",
                        [_to_sql(v) for v in full.values()],
                    )
            conn.execute("COMMIT")
        except (sqlite3.Error, TicketingEnvironmentError) as e:
            conn.execute("ROLLBACK")
            if isinstance(e, TicketingEnvironmentError):
                raise
            raise TicketingEnvironmentError(f"fixtures can't be inserted: {e}") from e
        finally:
            conn.close()
        for mail in self._mail_dir.glob("*.json"):
            mail.unlink()

    def mcp_servers(self) -> list[McpServer]:
        """Return the helpdesk server.

        Returns:
            list[McpServer]: One server named ``helpdesk``.
        """
        return [McpServer("helpdesk", self._running_url())]

    def snapshot(self) -> Snapshot:
        """Read every table and the sent emails, without volatile columns.

        Returns:
            Snapshot: ``customers``, ``tickets``, ``comments`` (per ticket in insertion
            order) and ``mail``, each row as plain JSON values.
        """
        result: Snapshot = {}
        conn = db.connect(self._db_path)
        try:
            for table in TABLES:
                order = "ticket_id, id" if table == "comments" else "id"
                rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()
                drop = VOLATILE.get(table, set())
                result[table] = [
                    {k: _from_sql(table, k, v) for k, v in dict(r).items() if k not in drop}
                    for r in rows
                ]
        finally:
            conn.close()
        mails = [json.loads(p.read_text()) for p in self._mail_dir.glob("*.json")]
        result["mail"] = sorted(
            ({"to": m["to"], "subject": m["subject"], "body": m["body"]} for m in mails),
            key=lambda m: (m["to"], m["subject"], m["body"]),
        )
        return result

    def teardown(self) -> None:
        """Stop the server and delete its files. Safe to call more than once."""
        if self._process is not None:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
        self._url = ""

    def describe(self) -> EnvironmentDescription:
        """Describe the tools and the tables fixtures can fill, for drafting.

        Returns:
            EnvironmentDescription: Tools from the server's tool list, the seedable tables
            and :data:`NOTES`.
        """

        async def tools() -> list[ToolSpec]:
            async with Client(self._running_url()) as client:
                listed = (await client.list_tools()).tools
            return [
                ToolSpec(
                    t.name,
                    t.description or "",
                    t.input_schema,
                    t.annotations.read_only_hint if t.annotations else None,
                )
                for t in listed
            ]

        conn = db.connect(self._db_path)
        try:
            tables = {t: sorted(_columns(conn, t)) for t in TABLES}
        finally:
            conn.close()
        return EnvironmentDescription(tools=asyncio.run(tools()), tables=tables, notes=NOTES)

    def call_tool(self, name: str, args: ToolArgs) -> ToolCall:
        """Call one tool on the server, as the agent would.

        Args:
            name (str): Tool name.
            args (ToolArgs): Arguments.

        Returns:
            ToolCall: With the structured result, or ``error`` set if the tool failed.
        """

        async def call() -> CallToolResult:
            async with Client(self._running_url()) as client:
                return await client.call_tool(name, args)

        result = asyncio.run(call())
        text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
        if result.is_error:
            return ToolCall(name=name, args=args, error=text or "tool call failed")
        content = result.structured_content
        if content is None:
            return ToolCall(name=name, args=args, result=text)
        value = content["result"] if set(content) == {"result"} else content
        return ToolCall(name=name, args=args, result=value)

    @property
    def _db_path(self) -> Path:
        return self._running_dir() / "helpdesk.db"

    @property
    def _mail_dir(self) -> Path:
        return self._running_dir() / "mail"

    def _running_dir(self) -> Path:
        if self._dir is None:
            raise TicketingEnvironmentError("environment is not set up")
        return self._dir

    def _running_url(self) -> str:
        if not self._url:
            raise TicketingEnvironmentError("environment is not set up")
        return self._url


class Agent:
    """The support agent, with one config."""

    def __init__(self, config: dict[str, Any]) -> None:
        """Create the agent from an agent config.

        Args:
            config (dict[str, Any]): ``model``, ``system_prompt`` and ``temperature``, as in
                :class:`ticketing_example.agent.AgentConfig`. ``max_tool_calls`` is set per
                scenario from ``max_steps``.
        """
        self.config = AgentConfig(**{k: v for k, v in config.items() if k != "max_tool_calls"})

    def send(
        self,
        message: str,
        mcp_servers: list[McpServer],
        max_steps: int,
        history: list[HistoryMessage],
    ) -> AgentTurn:
        """Ask the agent one message, after the scenario's chat.

        Args:
            message (str): The message under test.
            mcp_servers (list[McpServer]): The helpdesk server.
            max_steps (int): Becomes the agent's ``max_tool_calls``.
            history (list[HistoryMessage]): Earlier messages; only their text is passed,
                because the agent's chat has no tool calls.

        Returns:
            AgentTurn: The reply, every tool call and the token usage.
        """
        config = replace(self.config, max_tool_calls=max_steps)
        chat = [{"role": m.role, "content": m.content} for m in history]
        answer = SupportAgent(config, mcp_servers[0].url).ask(message, chat)
        return AgentTurn(
            reply=answer.text,
            tool_calls=[
                ToolCall(name=u.tool, args=u.arguments, result=u.output, error=u.failed)
                for u in answer.tool_uses
            ],
            usage=Usage(
                input_tokens=answer.prompt_tokens,
                output_tokens=answer.completion_tokens,
                model_calls=answer.model_calls,
                model=config.model or os.environ.get("AGENT_MODEL"),
            ),
        )


def make_environment() -> Environment:
    """Return the environment, referenced from ``probelauf.toml``."""
    return Environment()


def make_agent(config: dict[str, Any]) -> Agent:
    """Return the agent for one agent config, referenced from ``probelauf.toml``."""
    return Agent(config)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return cast(int, s.getsockname()[1])


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _to_sql(value: Any) -> Any:
    return int(value) if isinstance(value, bool) else value


def _from_sql(table: str, column: str, value: Any) -> Any:
    return bool(value) if (table, column) == ("comments", "public") else value
