"""Invoicing MCP server over streamable HTTP.

Every tool call opens its own database connection, so a reset done by another process
(the Probelauf environment adapter) is visible on the next call.
"""

import argparse
import hashlib
import json
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from invoicing_example import db
from invoicing_example.paths import PACKAGE_DIR

READ_ONLY = ToolAnnotations(read_only_hint=True)
"""Annotations for lookup tools."""

DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True)
"""Annotations for tools that change state or write to the outbox."""

STATUSES = ("open", "paid", "cancelled")
"""Valid invoice statuses."""


def build_server(db_path: str | Path) -> MCPServer:
    """Build the invoicing MCP server and register its tools.

    The tool docstrings are the tool descriptions the agent sees, so they stay plain.

    Args:
        db_path (str | Path): SQLite file with the schema from :func:`db.create_schema`.
            Each tool call opens its own connection from :func:`db.connect`.

    Returns:
        MCPServer: The server, not yet running. Start it with
        ``run("streamable-http", host=..., port=...)``.
    """
    server = MCPServer(
        "invoicing",
        instructions="Look up customers and invoices, record payments and send payment reminders.",
        log_level="WARNING",
    )

    @contextmanager
    def connection() -> Generator[sqlite3.Connection]:
        """Open a connection for one tool call and close it afterwards."""
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    @server.tool(annotations=READ_ONLY)
    def get_current_date() -> str:
        """Get today's date (YYYY-MM-DD)."""
        with connection() as conn:
            return db.now(conn).date().isoformat()

    @server.tool(annotations=READ_ONLY)
    def find_customers(name: str) -> list[dict[str, Any]]:
        """Find customers whose name contains the given text (case-insensitive)."""
        with connection() as conn:
            rows = conn.execute(
                "SELECT * FROM customers WHERE name LIKE ? ESCAPE '\\' ORDER BY name, id",
                (f"%{_escape_like(name)}%",),
            ).fetchall()
            return [dict(r) for r in rows]

    @server.tool(annotations=READ_ONLY)
    def get_customer(customer_id: str) -> dict[str, Any]:
        """Get a customer by ID."""
        with connection() as conn:
            return _customer(conn, customer_id)

    @server.tool(annotations=READ_ONLY)
    def get_invoices(
        customer_id: str,
        date_from: str | None = None,
        date_to: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """List a customer's invoices.

        Optionally filter by invoice date (date_from and date_to are inclusive, YYYY-MM-DD)
        and by status (open, paid or cancelled).
        """
        query = "SELECT * FROM invoices WHERE customer_id = ?"
        params: list[Any] = [customer_id]
        if date_from is not None:
            query += " AND date >= ?"
            params.append(_parse_date(date_from, "date_from"))
        if date_to is not None:
            query += " AND date <= ?"
            params.append(_parse_date(date_to, "date_to"))
        if status is not None:
            if status not in STATUSES:
                raise ToolError(f"invalid status {status!r}, expected one of {', '.join(STATUSES)}")
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY date, id"

        with connection() as conn:
            _customer(conn, customer_id)
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    @server.tool(annotations=DESTRUCTIVE)
    def mark_invoice_paid(invoice_id: str) -> dict[str, Any]:
        """Mark an open invoice as paid."""
        with connection() as conn:
            _open_invoice(conn, invoice_id)
            with conn:
                conn.execute(
                    "UPDATE invoices SET status = 'paid', paid_at = ? WHERE id = ?",
                    (db.iso(db.now(conn)), invoice_id),
                )
            return _invoice(conn, invoice_id)

    @server.tool(annotations=DESTRUCTIVE)
    def send_reminder(invoice_id: str) -> dict[str, Any]:
        """Send the customer a payment reminder for an open invoice."""
        with connection() as conn:
            invoice = _open_invoice(conn, invoice_id)
            payload = {"invoice_id": invoice_id, "customer_id": invoice["customer_id"]}
            with conn:
                conn.execute(
                    "INSERT INTO outbox (kind, payload, created_at) VALUES (?, ?, ?)",
                    ("reminder", json.dumps(payload, sort_keys=True), db.iso(db.now(conn))),
                )
            return {"sent": True, **payload}

    return server


def _customer(conn: sqlite3.Connection, customer_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if row is None:
        raise ToolError(f"customer {customer_id} not found")
    return dict(row)


def _invoice(conn: sqlite3.Connection, invoice_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if row is None:
        raise ToolError(f"invoice {invoice_id} not found")
    return dict(row)


def _open_invoice(conn: sqlite3.Connection, invoice_id: str) -> dict[str, Any]:
    """Return the invoice, or raise :exc:`ToolError` if it's missing or not open."""
    invoice = _invoice(conn, invoice_id)
    if invoice["status"] != "open":
        raise ToolError(f"invoice {invoice_id} is {invoice['status']}, not open")
    return invoice


def _parse_date(value: str, field: str) -> str:
    """Normalize a ``YYYY-MM-DD`` date, or raise :exc:`ToolError` naming ``field``."""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ToolError(f"{field} must be a date in YYYY-MM-DD format, got {value!r}") from None


def _escape_like(text: str) -> str:
    r"""Escape ``%``, ``_`` and ``\`` for a ``LIKE ... ESCAPE '\'`` pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --- demo data -------------------------------------------------------------------------

DEMO_CLOCK = "2026-10-14T09:30:00Z"
"""Frozen clock for ``--demo``, matching the example scenarios."""

DEMO_FIXTURES: dict[str, list[dict[str, Any]]] = {
    "customers": [
        {"id": "C-1182", "name": "Mark Weber", "email": "mark.weber@example.com"},
        {"id": "C-1201", "name": "Anna Schmidt", "email": "anna.schmidt@example.com"},
        {"id": "C-1307", "name": "Markus Weberling", "email": "m.weberling@example.com"},
    ],
    "invoices": [
        {"id": "INV-1022", "customer_id": "C-1182", "date": "2026-07-10", "due_date": "2026-08-09",
         "amount_cents": 48000, "status": "open"},
        {"id": "INV-1031", "customer_id": "C-1182", "date": "2026-07-20", "due_date": "2026-08-19",
         "amount_cents": 125000, "status": "paid", "paid_at": "2026-08-02T10:15:00Z"},
        {"id": "INV-1043", "customer_id": "C-1182", "date": "2026-08-28", "due_date": "2026-09-27",
         "amount_cents": 89900, "status": "open"},
        {"id": "INV-1050", "customer_id": "C-1201", "date": "2026-09-05", "due_date": "2026-10-05",
         "amount_cents": 21000, "status": "paid", "paid_at": "2026-09-20T08:00:00Z"},
        {"id": "INV-1058", "customer_id": "C-1201", "date": "2026-09-30", "due_date": "2026-10-30",
         "amount_cents": 34500, "status": "cancelled"},
        {"id": "INV-1061", "customer_id": "C-1307", "date": "2026-10-01", "due_date": "2026-10-31",
         "amount_cents": 15000, "status": "open"},
    ],
}  # fmt: skip
"""Demo data for ``--demo``, with distractors: a similar customer name, out-of-window
invoices and every status."""


class ServerStartError(RuntimeError):
    """The server process exited or didn't accept connections in time."""


@dataclass(frozen=True)
class RunningServer:
    """A server started by :func:`start_in_background`.

    Attributes:
        url (str): The streamable HTTP endpoint.
        db_path (Path): The server's SQLite file.
        process (subprocess.Popen[bytes]): The server process.
        work_dir (Path): Temporary folder with the database and ``server.log``.
    """

    url: str
    db_path: Path
    process: subprocess.Popen[bytes]
    work_dir: Path

    def stop(self) -> None:
        """Stop the server and delete its temporary folder. Safe to call twice."""
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        shutil.rmtree(self.work_dir, ignore_errors=True)


def start_in_background(startup_timeout: float = 15.0) -> RunningServer:
    """Start a server on a new, empty database and a free port, and wait until it listens.

    Args:
        startup_timeout (float): Seconds to wait for the server to accept connections.

    Returns:
        RunningServer: The server; call :meth:`RunningServer.stop` when done.

    Raises:
        ServerStartError: The server exited, or didn't listen within ``startup_timeout``.
            The message ends with the tail of its log.
    """
    work_dir = Path(tempfile.mkdtemp(prefix="invoicing-"))
    db_path = work_dir / "invoicing.db"
    conn = db.connect(db_path)
    try:
        db.create_schema(conn)
    finally:
        conn.close()
    port = _free_port()
    with (work_dir / "server.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "invoicing_example.server", "--db", str(db_path),
             "--port", str(port)],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=PACKAGE_DIR.parent,
        )  # fmt: skip
    server = RunningServer(f"http://127.0.0.1:{port}/mcp", db_path, process, work_dir)
    try:
        _wait_until_listening(server, port, startup_timeout)
    except ServerStartError:
        server.stop()
        raise
    return server


def code_version() -> str:
    """Return the version of the code that runs: the package's source files.

    Returns:
        str: The last git commit that touched the package, plus ``-dirty`` if it has
        uncommitted changes. Outside a git checkout, ``src-`` and a hash of the source files.
    """
    try:
        sha = _git("log", "-1", "--format=%H", "--", ".")
        dirty = _git("status", "--porcelain", "--", ".")
    except (OSError, subprocess.CalledProcessError):
        sha = dirty = ""
    if sha:
        return f"{sha}-dirty" if dirty else sha
    digest = hashlib.sha256()
    for path in sorted(PACKAGE_DIR.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return f"src-{digest.hexdigest()[:12]}"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_until_listening(server: RunningServer, port: int, timeout: float) -> None:
    """Poll the port until the server accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.process.poll() is not None:
            raise ServerStartError(
                f"invoicing-server exited with code {server.process.returncode}:\n"
                + _log_tail(server)
            )
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise ServerStartError(
        f"invoicing-server not reachable on port {port} after {timeout}s:\n{_log_tail(server)}"
    )


def _log_tail(server: RunningServer, lines: int = 20) -> str:
    try:
        text = (server.work_dir / "server.log").read_text(errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=PACKAGE_DIR, capture_output=True, text=True, check=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> None:
    """Run ``invoicing-server``: create the schema, optionally seed demo data, serve.

    Args:
        argv (list[str] | None): Command line arguments, defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(prog="invoicing-server", description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="SQLite file (created if missing)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="replace the DB contents with demo data and freeze the clock",
    )
    args = parser.parse_args(argv)

    conn = db.connect(args.db)
    try:
        db.create_schema(conn)
        if args.demo:
            db.clear(conn)
            db.seed(conn, DEMO_FIXTURES)
            db.set_clock(conn, DEMO_CLOCK)
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("customers", "invoices", "outbox")
        }
        frozen = conn.execute("SELECT now FROM _probelauf_clock").fetchone()
    finally:
        conn.close()

    data = ", ".join(f"{n} {t}" for t, n in counts.items())
    clock = f"frozen at {frozen['now']}" if frozen else "real time"
    print(
        f"invoicing-server listening on http://{args.host}:{args.port}/mcp\n"
        f"  db:    {args.db}{' (demo data loaded)' if args.demo else ''}\n"
        f"  data:  {data}\n"
        f"  clock: {clock}\n"
        "Press Ctrl+C to stop.",
        flush=True,
    )
    build_server(args.db).run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
