"""Schema and state control for the invoicing database.

Everything Probelauf needs to make runs reproducible lives here: :func:`clear` and
:func:`seed` for the start state, :func:`set_clock` for a frozen "now", and the ``outbox``
table that captures side effects instead of executing them.
"""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    email TEXT
);

CREATE TABLE IF NOT EXISTS invoices (
    id           TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers(id),
    date         TEXT NOT NULL,
    due_date     TEXT,
    amount_cents INTEGER NOT NULL DEFAULT 0,
    currency     TEXT NOT NULL DEFAULT 'EUR',
    status       TEXT NOT NULL CHECK (status IN ('open', 'paid', 'cancelled')),
    paid_at      TEXT
);

CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS _probelauf_clock (
    now TEXT NOT NULL
);
"""
"""DDL for all tables. Dates are ISO 8601 text, so string comparison orders them."""

SEEDABLE_TABLES = ("customers", "invoices", "outbox")
"""Tables fixtures may fill, in foreign-key order. The clock is set with :func:`set_clock`."""

_CLEAR_ORDER = ("outbox", "invoices", "customers", "_probelauf_clock")


class SeedError(ValueError):
    """Fixtures reference an unknown table or column."""


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the database with row access by name and foreign keys enforced.

    Args:
        path (str | Path): SQLite file, created if missing.

    Returns:
        sqlite3.Connection: Connection whose rows are :class:`sqlite3.Row`.
    """
    conn = sqlite3.connect(path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all tables from :data:`SCHEMA` that don't exist yet.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
    """
    conn.executescript(SCHEMA)


def clear(conn: sqlite3.Connection) -> None:
    """Delete all rows, unset the clock and restart outbox ids at 1.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
    """
    with conn:
        for table in _CLEAR_ORDER:
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'outbox'")


def seed(conn: sqlite3.Connection, fixtures: dict[str, list[dict[str, Any]]]) -> None:
    """Insert fixture rows in foreign-key order, in one transaction.

    Call :func:`clear` first for a clean start state. ``dict`` and ``list`` values are stored
    as JSON, e.g. an ``outbox`` payload.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
        fixtures (dict[str, list[dict[str, Any]]]): Table name to rows, as in
            :attr:`probelauf.Scenario.fixtures`. Tables must be in :data:`SEEDABLE_TABLES`.

    Raises:
        SeedError: A table or column is unknown. Raised before any row is inserted.
        sqlite3.IntegrityError: A row violates a constraint, e.g. an unknown customer.
    """
    unknown = sorted(set(fixtures) - set(SEEDABLE_TABLES))
    if unknown:
        raise SeedError(f"unknown table(s): {', '.join(unknown)}")
    for table, rows in fixtures.items():
        columns = _columns(conn, table)
        for row in rows:
            extra = sorted(set(row) - columns)
            if extra:
                raise SeedError(f"unknown column(s) in {table}: {', '.join(extra)}")

    with conn:
        for table in SEEDABLE_TABLES:
            for row in fixtures.get(table, []):
                values = {k: _to_sql(v) for k, v in row.items()}
                cols = ", ".join(values)
                marks = ", ".join("?" for _ in values)
                conn.execute(
                    f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(values.values())
                )


def set_clock(conn: sqlite3.Connection, now: datetime | str) -> None:
    """Freeze "now" for :func:`now`.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
        now (datetime | str): Aware datetime or ISO 8601 string with offset,
            e.g. ``"2026-10-14T09:30:00Z"``.

    Raises:
        ValueError: ``now`` has no timezone or isn't valid ISO 8601.
    """
    if isinstance(now, str):
        now = datetime.fromisoformat(now)
    if now.tzinfo is None:
        raise ValueError("clock must be timezone-aware")
    with conn:
        conn.execute("DELETE FROM _probelauf_clock")
        conn.execute("INSERT INTO _probelauf_clock (now) VALUES (?)", (iso(now),))


def now(conn: sqlite3.Connection) -> datetime:
    """Return the current time as the system sees it.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.

    Returns:
        datetime: The clock from :func:`set_clock` if set, else the real UTC time.
    """
    row = conn.execute("SELECT now FROM _probelauf_clock LIMIT 1").fetchone()
    if row is None:
        return datetime.now(UTC)
    return datetime.fromisoformat(row["now"])


def iso(dt: datetime) -> str:
    """Format an aware datetime as UTC ISO 8601 with a ``Z`` suffix.

    Args:
        dt (datetime): Timezone-aware datetime.

    Returns:
        str: E.g. ``"2026-10-14T09:30:00Z"``.
    """
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _to_sql(value: Any) -> Any:
    """Store dicts and lists as canonical JSON text."""
    if isinstance(value, dict | list):
        return json.dumps(value, sort_keys=True)
    return value
