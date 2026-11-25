"""Probelauf adapters for the invoicing example.

Connects the invoicing server and agent to Probelauf through its public API only. The
factories are referenced from ``examples/invoicing/.probelauf/probelauf.toml``.
"""

import asyncio
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp_types import CallToolResult, TextContent
from openai import AsyncOpenAI

from invoicing_example import db
from invoicing_example.agent import AgentConfig, TokenUsage, run_agent
from probelauf import (
    AgentTurn,
    EnvironmentDescription,
    HistoryMessage,
    McpServer,
    Scenario,
    Snapshot,
    ToolCall,
    ToolSpec,
    Usage,
)

EXAMPLE_DIR = Path(__file__).resolve().parents[2]
"""``examples/invoicing/``, the directory :meth:`InvoicingEnvironment.version` describes."""

SNAPSHOT_TABLES = {"customers": "id", "invoices": "id", "outbox": "id"}
"""Table name to the primary key its rows are sorted by in a snapshot."""

_CODE_PATHS = ("src", "pyproject.toml")
"""Git pathspecs for the code that runs: not ``.probelauf/``, tests or docs."""

VOLATILE_COLUMNS = {"outbox": {"id"}}
"""Columns left out of snapshots, because they don't come from fixtures or the clock."""

DESCRIPTION_NOTES = """\
Fixture values: dates are YYYY-MM-DD strings, timestamps ISO 8601 with Z, amounts in cents.
Invoice status is one of open, paid, cancelled; paid invoices have paid_at set.
outbox rows in fixtures have kind, payload (a JSON object) and created_at. In snapshots, and
so in end_state predicates, outbox.id is left out and the payload keys (invoice_id,
customer_id) are columns of their own. Tools that write use the frozen clock as the time."""
"""Extra context for drafters, returned by :meth:`InvoicingEnvironment.describe`."""


class InvoicingEnvironmentError(RuntimeError):
    """The invoicing server couldn't be started or the environment isn't set up."""


class InvoicingEnvironment:
    """:class:`~probelauf.Environment` for the invoicing example.

    Runs one ``invoicing-server`` subprocess on a temporary SQLite file for the whole run,
    and resets the database in place between scenarios.

    Attributes:
        startup_timeout (float): Seconds to wait for the server to accept connections.
    """

    def __init__(self, startup_timeout: float = 15.0) -> None:
        """Create the environment. Nothing starts until :meth:`setup`.

        Args:
            startup_timeout (float): Seconds to wait for the server in :meth:`setup`.
        """
        self.startup_timeout = startup_timeout
        self._tmp_dir: Path | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._port: int | None = None

    @property
    def db_path(self) -> Path:
        """Path: The server's SQLite file.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
        """
        if self._tmp_dir is None:
            raise InvoicingEnvironmentError("environment is not set up")
        return self._tmp_dir / "invoicing.db"

    def version(self) -> str:
        """Return the git commit of the code that runs: ``src/`` and ``pyproject.toml``.

        Scenarios, configs and benchmarks in ``.probelauf/`` are versioned on their own
        axes, and tests and docs don't change behaviour, so none of them change the
        environment version.

        Returns:
            str: The last commit that touched that code, plus ``-dirty`` if it has
            uncommitted changes. ``"unknown"`` outside a git checkout or without git.
        """
        try:
            sha = _git("log", "-1", "--format=%H", "--", *_CODE_PATHS)
            dirty = _git("status", "--porcelain", "--", *_CODE_PATHS)
        except (OSError, subprocess.CalledProcessError):
            return "unknown"
        if not sha:
            return "unknown"
        return f"{sha}-dirty" if dirty else sha

    def setup(self) -> None:
        """Create a temporary database and start ``invoicing-server`` on a free port.

        Raises:
            InvoicingEnvironmentError: Already set up, or the server exits or isn't
                reachable within :attr:`startup_timeout`.
        """
        if self._proc is not None:
            raise InvoicingEnvironmentError("environment is already set up")
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="probelauf-invoicing-"))
        conn = db.connect(self.db_path)
        try:
            db.create_schema(conn)
        finally:
            conn.close()

        self._port = _free_port()
        log = (self._tmp_dir / "server.log").open("wb")
        self._proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "invoicing_example.server",
                "--db",
                str(self.db_path),
                "--port",
                str(self._port),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        log.close()
        try:
            self._wait_until_listening()
        except InvoicingEnvironmentError:
            self.teardown()
            raise

    def reset(self, scenario: Scenario) -> None:
        """Clear the database, seed the scenario's fixtures and freeze its clock.

        Args:
            scenario (Scenario): Provides :attr:`~probelauf.Scenario.fixtures` and
                :attr:`~probelauf.Scenario.clock`.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
            invoicing_example.db.SeedError: The fixtures name an unknown table or column.
        """
        conn = db.connect(self.db_path)
        try:
            db.clear(conn)
            db.seed(conn, scenario.fixtures)
            db.set_clock(conn, scenario.clock)
        finally:
            conn.close()

    def mcp_servers(self) -> list[McpServer]:
        """Return the invoicing server's endpoint.

        Returns:
            list[McpServer]: One :class:`~probelauf.McpServer` named ``invoicing``.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
        """
        if self._port is None:
            raise InvoicingEnvironmentError("environment is not set up")
        return [McpServer("invoicing", f"http://127.0.0.1:{self._port}/mcp")]

    def snapshot(self) -> Snapshot:
        """Read the domain tables and the outbox.

        Rows are sorted by primary key. ``outbox.id`` is left out, and the JSON
        ``outbox.payload`` is flattened into the row (``invoice_id``, ``customer_id``).
        ``outbox.created_at`` is kept, since it comes from the frozen clock.

        Returns:
            Snapshot: Table name to rows, see :data:`SNAPSHOT_TABLES`.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
        """
        conn = db.connect(self.db_path)
        try:
            return {
                table: [
                    _snapshot_row(table, dict(row))
                    for row in conn.execute(f"SELECT * FROM {table} ORDER BY {key}")
                ]
                for table, key in SNAPSHOT_TABLES.items()
            }
        finally:
            conn.close()

    def describe(self) -> EnvironmentDescription:
        """Describe the server's tools and the fixture tables.

        Returns:
            EnvironmentDescription: Tools from MCP ``tools/list``, the columns of
            :data:`~invoicing_example.db.SEEDABLE_TABLES` and :data:`DESCRIPTION_NOTES`.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
        """
        tools = asyncio.run(self._list_tools())
        conn = db.connect(self.db_path)
        try:
            tables = {
                table: [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
                for table in db.SEEDABLE_TABLES
            }
        finally:
            conn.close()
        return EnvironmentDescription(tools=tools, tables=tables, notes=DESCRIPTION_NOTES)

    def call_tool(self, name: str, args: dict[str, Any]) -> ToolCall:
        """Call one tool on the server, against the current database.

        Args:
            name (str): Tool name.
            args (dict[str, Any]): Arguments.

        Returns:
            ToolCall: With the structured result, or ``error`` set if the tool failed.

        Raises:
            InvoicingEnvironmentError: :meth:`setup` hasn't run.
        """
        return asyncio.run(self._call_tool(name, args))

    async def _list_tools(self) -> list[ToolSpec]:
        async with Client(self.mcp_servers()[0].url) as client:
            tools = (await client.list_tools()).tools
        return [
            ToolSpec(
                name=t.name,
                description=t.description or "",
                input_schema=t.input_schema,
                read_only=t.annotations.read_only_hint if t.annotations else None,
            )
            for t in tools
        ]

    async def _call_tool(self, name: str, args: dict[str, Any]) -> ToolCall:
        async with Client(self.mcp_servers()[0].url) as client:
            try:
                result = await client.call_tool(name, args)
            except MCPError as e:
                return ToolCall(name=name, args=args, error=str(e))
        if result.is_error:
            return ToolCall(name=name, args=args, error=_text(result) or "tool call failed")
        return ToolCall(name=name, args=args, result=_structured(result))

    def teardown(self) -> None:
        """Stop the server and delete the temporary database. Safe to call twice."""
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
            self._proc = None
        if self._tmp_dir is not None:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None
        self._port = None

    def _wait_until_listening(self) -> None:
        """Poll the port until the server accepts connections."""
        assert self._proc is not None and self._port is not None
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise InvoicingEnvironmentError(
                    f"invoicing-server exited with code {self._proc.returncode}:\n"
                    + self._log_tail()
                )
            try:
                with socket.create_connection(("127.0.0.1", self._port), timeout=0.2):
                    return
            except OSError:
                time.sleep(0.05)
        raise InvoicingEnvironmentError(
            f"invoicing-server not reachable on port {self._port} after "
            f"{self.startup_timeout}s:\n{self._log_tail()}"
        )

    def _log_tail(self, lines: int = 20) -> str:
        assert self._tmp_dir is not None
        try:
            text = (self._tmp_dir / "server.log").read_text(errors="replace")
        except OSError:
            return ""
        return "\n".join(text.splitlines()[-lines:])


class InvoicingAgent:
    """:class:`~probelauf.AgentUnderTest` that wraps :func:`~invoicing_example.agent.run_agent`.

    Attributes:
        config (AgentConfig): The agent variant.
    """

    def __init__(self, config: AgentConfig, client: AsyncOpenAI | None = None) -> None:
        """Create the agent.

        Args:
            config (AgentConfig): The agent variant.
            client (AsyncOpenAI | None): OpenAI client, see
                :func:`~invoicing_example.agent.run_agent`.
        """
        self.config = config
        self._client = client

    def send(
        self,
        message: str,
        mcp_servers: list[McpServer],
        max_steps: int,
        history: list[HistoryMessage],
    ) -> AgentTurn:
        """Answer one message against the first MCP server, after the given history.

        Args:
            message (str): The user message under test.
            mcp_servers (list[McpServer]): Endpoints from
                :meth:`InvoicingEnvironment.mcp_servers`. Only the first is used.
            max_steps (int): Maximum number of tool calls.
            history (list[HistoryMessage]): Earlier messages, passed to the agent as dicts
                with ``role``, ``content`` and ``tool_calls``.

        Returns:
            AgentTurn: The reply, every step as a :class:`~probelauf.ToolCall`, and the tokens
            of every model call as :class:`~probelauf.Usage`.

        Raises:
            ValueError: ``mcp_servers`` is empty.
        """
        if not mcp_servers:
            raise ValueError("InvoicingAgent needs at least one MCP server")
        tokens = TokenUsage()
        reply, steps = run_agent(
            self.config,
            message,
            mcp_servers[0].url,
            max_steps,
            history=[m.model_dump(mode="json") for m in history],
            client=self._client,
            usage=tokens,
        )
        return AgentTurn(
            reply=reply,
            tool_calls=[
                ToolCall(name=s.name, args=s.args, result=s.result, error=s.error) for s in steps
            ],
            usage=Usage(
                input_tokens=tokens.input_tokens,
                output_tokens=tokens.output_tokens,
                model_calls=tokens.model_calls,
                model=self.config.model,
            ),
        )


def make_environment() -> InvoicingEnvironment:
    """Return a new :class:`InvoicingEnvironment`. Referenced from ``probelauf.toml``."""
    return InvoicingEnvironment()


def make_agent(config: dict[str, Any]) -> InvoicingAgent:
    """Return an :class:`InvoicingAgent`. Referenced from ``probelauf.toml``.

    Args:
        config (dict[str, Any]): Parsed agent config YAML, see
            :meth:`~invoicing_example.agent.AgentConfig.from_dict`.

    Returns:
        InvoicingAgent: The agent.

    Raises:
        invoicing_example.agent.AgentConfigError: The config is invalid.
    """
    return InvoicingAgent(AgentConfig.from_dict(config))


def _snapshot_row(table: str, row: dict[str, Any]) -> dict[str, Any]:
    """Drop volatile columns; flatten an outbox payload into the row.

    Payload keys become columns, so ``end_state`` predicates can match them directly, e.g.
    ``where: {kind: reminder, invoice_id: INV-3007}``. A key that clashes with a real column
    is kept as ``payload.<key>``.
    """
    for column in VOLATILE_COLUMNS.get(table, ()):
        row.pop(column, None)
    if table == "outbox":
        payload = json.loads(row.pop("payload"))
        for key, value in payload.items():
            row[key if key not in row else f"payload.{key}"] = value
    return row


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=EXAMPLE_DIR, capture_output=True, text=True, check=True
    ).stdout.strip()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _structured(result: CallToolResult) -> Any:
    """Structured content without the SDK's ``{"result": ...}`` wrapper, else the text."""
    content = result.structured_content
    if content is None:
        return _text(result)
    if set(content) == {"result"}:
        return content["result"]
    return content


def _text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))
