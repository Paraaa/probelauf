import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from invoicing_example import db


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = db.connect(tmp_path / "test.db")
    db.create_schema(c)
    return c


CUSTOMER = {"id": "C-1", "name": "Mark Weber"}


def test_seed_rejects_unknown_table(conn: sqlite3.Connection) -> None:
    with pytest.raises(db.SeedError, match=r"unknown table.*payments"):
        db.seed(conn, {"customers": [CUSTOMER], "payments": [{"id": "P-1"}]})
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_seed_rejects_unknown_column_before_inserting(conn: sqlite3.Connection) -> None:
    invoice = {"id": "INV-1", "customer": "C-1", "date": "2026-07-01", "status": "open"}
    with pytest.raises(db.SeedError, match=r"invoices: customer$"):
        db.seed(conn, {"customers": [CUSTOMER], "invoices": [invoice]})
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0


def test_seed_rejects_clock_table(conn: sqlite3.Connection) -> None:
    with pytest.raises(db.SeedError):
        db.seed(conn, {"_probelauf_clock": [{"now": "2026-01-01T00:00:00Z"}]})


def test_seed_inserts_in_foreign_key_order(conn: sqlite3.Connection) -> None:
    invoice = {"id": "INV-1", "customer_id": "C-1", "date": "2026-07-01", "status": "open"}
    db.seed(conn, {"invoices": [invoice], "customers": [CUSTOMER]})
    row = conn.execute("SELECT * FROM invoices").fetchone()
    assert (row["customer_id"], row["currency"], row["amount_cents"]) == ("C-1", "EUR", 0)


def test_seed_stores_json_payloads(conn: sqlite3.Connection) -> None:
    row = {"kind": "reminder", "payload": {"b": 1, "a": 2}, "created_at": "2026-01-01T00:00:00Z"}
    db.seed(conn, {"outbox": [row]})
    assert conn.execute("SELECT payload FROM outbox").fetchone()[0] == '{"a": 2, "b": 1}'


def test_clear_empties_tables_unsets_clock_and_restarts_outbox_ids(
    conn: sqlite3.Connection,
) -> None:
    row: dict[str, Any] = {"kind": "reminder", "payload": {}, "created_at": "2026-01-01T00:00:00Z"}
    db.seed(conn, {"customers": [CUSTOMER], "outbox": [row, row]})
    db.set_clock(conn, "2026-01-01T00:00:00Z")

    db.clear(conn)

    for table in ("customers", "invoices", "outbox", "_probelauf_clock"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    db.seed(conn, {"outbox": [row]})
    assert conn.execute("SELECT id FROM outbox").fetchone()[0] == 1


def test_now_follows_clock_and_falls_back_to_real_time(conn: sqlite3.Connection) -> None:
    db.set_clock(conn, "2026-10-14T11:30:00+02:00")
    assert db.now(conn) == datetime(2026, 10, 14, 9, 30, tzinfo=UTC)
    assert conn.execute("SELECT now FROM _probelauf_clock").fetchone()[0] == "2026-10-14T09:30:00Z"

    db.clear(conn)
    assert abs((db.now(conn) - datetime.now(UTC)).total_seconds()) < 5


def test_set_clock_requires_timezone(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="timezone"):
        db.set_clock(conn, datetime(2026, 10, 14, 9, 30))
