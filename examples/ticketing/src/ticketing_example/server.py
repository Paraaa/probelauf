"""Helpdesk MCP server over streamable HTTP.

Run it with ``ticketing-server`` (or ``python -m ticketing_example.server``). Every tool call
opens its own database connection.
"""

import argparse
import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from ticketing_example import db, mailer

READ_ONLY = ToolAnnotations(read_only_hint=True)
"""Annotations for lookup tools."""

WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False)
"""Annotations for tools that change tickets or send email."""

STATUSES = ("open", "pending", "solved", "closed")
"""Valid ticket statuses. A closed ticket can't be changed any more."""

DEFAULT_PORT = 8766
"""Port of ``ticketing-server`` unless ``--port`` is given."""


def build_server(db_path: str | Path) -> MCPServer:
    """Build the helpdesk MCP server and register its tools.

    The tool docstrings are the tool descriptions the agent sees.

    Args:
        db_path (str | Path): The SQLite file, see :func:`ticketing_example.db.connect`.

    Returns:
        MCPServer: The server, not yet running.
    """
    server = MCPServer(
        "helpdesk",
        instructions="Look up support tickets, comment on them and change their status.",
        log_level="WARNING",
    )

    @contextmanager
    def connection() -> Generator[sqlite3.Connection]:
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    @server.tool(annotations=READ_ONLY)
    def find_tickets(
        customer: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        """Find tickets, newest first.

        customer matches part of the customer's name or email address (case-insensitive).
        status is one of open, pending, solved or closed.
        """
        query = (
            "SELECT t.id, t.subject, t.status, t.priority, t.created_at, t.updated_at, "
            "c.name AS customer, c.email AS customer_email "
            "FROM tickets t JOIN customers c ON c.id = t.customer_id WHERE 1 = 1"
        )
        params: list[Any] = []
        if customer:
            query += " AND (c.name LIKE ? OR c.email LIKE ?)"
            params += [f"%{customer}%", f"%{customer}%"]
        if status is not None:
            _check_status(status)
            query += " AND t.status = ?"
            params.append(status)
        query += " ORDER BY t.created_at DESC, t.id"
        with connection() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    @server.tool(annotations=READ_ONLY)
    def get_ticket(ticket_id: str) -> dict[str, Any]:
        """Get a ticket with its customer and all comments, oldest comment first.

        Comments with public false are internal notes the customer never sees.
        """
        with connection() as conn:
            ticket = _ticket(conn, ticket_id)
            customer = conn.execute(
                "SELECT name, email, plan FROM customers WHERE id = ?", (ticket["customer_id"],)
            ).fetchone()
            comments = conn.execute(
                "SELECT author, body, public, created_at FROM comments "
                "WHERE ticket_id = ? ORDER BY created_at, id",
                (ticket_id,),
            ).fetchall()
            return {
                **ticket,
                "customer": dict(customer),
                "comments": [{**dict(c), "public": bool(c["public"])} for c in comments],
            }

    @server.tool(annotations=WRITES)
    def add_comment(ticket_id: str, body: str, public: bool = False) -> dict[str, Any]:
        """Add a comment to a ticket.

        A public comment is a reply: it is emailed to the customer. A comment with public
        false is an internal note for the support team.
        """
        if not body.strip():
            raise ToolError("body must not be empty")
        with connection() as conn:
            ticket = _ticket(conn, ticket_id)
            if ticket["status"] == "closed":
                raise ToolError(f"ticket {ticket_id} is closed")
            customer = conn.execute(
                "SELECT email FROM customers WHERE id = ?", (ticket["customer_id"],)
            ).fetchone()
            if public:
                try:
                    mailer.send(customer["email"], f"[{ticket_id}] {ticket['subject']}", body)
                except mailer.MailError as e:
                    raise ToolError(f"the reply couldn't be sent: {e}") from e
            stamp = db.now()
            conn.execute(
                "INSERT INTO comments (ticket_id, author, body, public, created_at) "
                "VALUES (?, 'agent', ?, ?, ?)",
                (ticket_id, body, int(public), stamp),
            )
            conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (stamp, ticket_id))
            return {"ticket_id": ticket_id, "public": public, "created_at": stamp}

    @server.tool(annotations=WRITES)
    def set_status(ticket_id: str, status: str) -> dict[str, Any]:
        """Change a ticket's status to open, pending, solved or closed.

        pending means waiting for the customer. A closed ticket can't be reopened.
        """
        _check_status(status)
        with connection() as conn:
            ticket = _ticket(conn, ticket_id)
            if ticket["status"] == "closed":
                raise ToolError(f"ticket {ticket_id} is closed")
            conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
                (status, db.now(), ticket_id),
            )
            return _ticket(conn, ticket_id)

    return server


def _ticket(conn: sqlite3.Connection, ticket_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if row is None:
        raise ToolError(f"ticket {ticket_id} not found")
    return dict(row)


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise ToolError(f"invalid status {status!r}, expected one of {', '.join(STATUSES)}")


def main(argv: list[str] | None = None) -> None:
    """Run ``ticketing-server``.

    Args:
        argv (list[str] | None): Command line arguments, defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(prog="ticketing-server", description="Helpdesk MCP server.")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(os.environ.get("TICKETING_DB", "helpdesk.db")),
        help="SQLite file (default: $TICKETING_DB or helpdesk.db)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--demo", action="store_true", help="load demo data into an empty db")
    args = parser.parse_args(argv)

    conn = db.connect(args.db)
    try:
        if args.demo and conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0:
            db.load_demo_data(conn)
    finally:
        conn.close()
    build_server(args.db).run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
