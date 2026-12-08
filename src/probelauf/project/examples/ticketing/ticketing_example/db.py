"""SQLite storage of the helpdesk: customers, tickets and their comments."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id     TEXT PRIMARY KEY,
    name   TEXT NOT NULL,
    email  TEXT NOT NULL UNIQUE,
    plan   TEXT NOT NULL DEFAULT 'basic' CHECK (plan IN ('basic', 'business'))
);
CREATE TABLE IF NOT EXISTS tickets (
    id           TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers(id),
    subject      TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'open'
                 CHECK (status IN ('open', 'pending', 'solved', 'closed')),
    priority     TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'urgent')),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   TEXT NOT NULL REFERENCES tickets(id),
    author      TEXT NOT NULL,
    body        TEXT NOT NULL,
    public      INTEGER NOT NULL CHECK (public IN (0, 1)),
    created_at  TEXT NOT NULL
);
"""
"""The database schema. Comment ids are assigned by SQLite."""

DEMO_DATA = """
INSERT INTO customers VALUES
    ('CU-1', 'Nordlicht GmbH', 'it@nordlicht.example', 'business'),
    ('CU-2', 'Jana Berger', 'jana.berger@example.com', 'basic'),
    ('CU-3', 'Berger & Co', 'support@berger-co.example', 'business');
INSERT INTO tickets VALUES
    ('T-101', 'CU-1', 'VPN drops every hour', 'open', 'urgent',
     '2026-11-02T08:15:00+00:00', '2026-11-02T08:15:00+00:00'),
    ('T-102', 'CU-2', 'Invoice address wrong', 'pending', 'low',
     '2026-11-03T13:40:00+00:00', '2026-11-04T09:00:00+00:00'),
    ('T-103', 'CU-3', 'Cannot log in after password reset', 'open', 'normal',
     '2026-11-05T10:05:00+00:00', '2026-11-05T10:05:00+00:00');
INSERT INTO comments (ticket_id, author, body, public, created_at) VALUES
    ('T-101', 'customer', 'Since Monday the VPN disconnects every hour.', 1,
     '2026-11-02T08:15:00+00:00'),
    ('T-102', 'agent', 'Asked the customer for the new address.', 1,
     '2026-11-04T09:00:00+00:00');
"""
"""A few rows to try the server by hand (``ticketing-server --demo``)."""


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the database with foreign keys on and rows as :class:`sqlite3.Row`.

    Args:
        path (str | Path): The SQLite file. Created with the schema if it doesn't exist.

    Returns:
        sqlite3.Connection: The open connection, in autocommit mode.
    """
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def load_demo_data(conn: sqlite3.Connection) -> None:
    """Insert :data:`DEMO_DATA` into an empty database.

    Args:
        conn (sqlite3.Connection): From :func:`connect`.
    """
    conn.executescript(DEMO_DATA)


def now() -> str:
    """Return the current time as an ISO 8601 string in UTC, for ``created_at`` and friends.

    Returns:
        str: E.g. ``"2026-11-05T10:05:00+00:00"``.
    """
    return datetime.now(UTC).isoformat(timespec="seconds")
