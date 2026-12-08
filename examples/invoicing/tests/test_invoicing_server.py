import json
import sqlite3
from typing import Any

from invoicing_helpers import RunningServer, result_text

from invoicing_example import db


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [r["id"] for r in rows]


def _domain_state(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    return {
        t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")]
        for t in ("customers", "invoices")
    }


# --- tool list -------------------------------------------------------------------------


def test_tools_and_annotations(server: RunningServer) -> None:
    tools = {t.name: t for t in server.tools()}
    read_only = {"get_current_date", "find_customers", "get_customer", "get_invoices"}
    destructive = {"mark_invoice_paid", "send_reminder"}
    assert set(tools) == read_only | destructive
    annotations = {name: tool.annotations for name, tool in tools.items()}
    for name in read_only:
        hints = annotations[name]
        assert hints is not None and hints.read_only_hint is True
    for name in destructive:
        hints = annotations[name]
        assert hints is not None and hints.read_only_hint is False
        assert hints.destructive_hint is True
    assert all(t.description for t in tools.values())


# --- clock -----------------------------------------------------------------------------


def test_get_current_date_follows_set_clock(server: RunningServer) -> None:
    assert server.data("get_current_date") == "2026-10-14"

    conn = db.connect(server.db_path)
    db.set_clock(conn, "2027-02-28T23:59:00Z")
    conn.close()

    assert server.data("get_current_date") == "2027-02-28"


# --- lookups ---------------------------------------------------------------------------


def test_find_customers_is_case_insensitive_substring(server: RunningServer) -> None:
    assert _ids(server.data("find_customers", name="WEB")) == ["C-1"]
    assert _ids(server.data("find_customers", name="a")) == ["C-2", "C-1"]  # sorted by name
    assert server.data("find_customers", name="%") == []


def test_get_customer(server: RunningServer) -> None:
    assert server.data("get_customer", customer_id="C-2")["name"] == "Anna Schmidt"
    result = server.call("get_customer", customer_id="C-404")
    assert result.is_error
    assert "C-404 not found" in result_text(result)


def test_get_invoices_date_filter_is_inclusive(server: RunningServer) -> None:
    q3 = server.data(
        "get_invoices", customer_id="C-1", date_from="2026-07-01", date_to="2026-09-30"
    )
    assert _ids(q3) == ["INV-2", "INV-3", "INV-4"]
    assert _ids(server.data("get_invoices", customer_id="C-1", date_from="2026-10-01")) == ["INV-5"]
    assert _ids(server.data("get_invoices", customer_id="C-1", date_to="2026-06-30")) == ["INV-1"]


def test_get_invoices_filters_by_status_and_customer(server: RunningServer) -> None:
    assert _ids(server.data("get_invoices", customer_id="C-1", status="open")) == [
        "INV-1",
        "INV-3",
        "INV-5",
    ]
    assert _ids(server.data("get_invoices", customer_id="C-2")) == ["INV-6"]


def test_get_invoices_rejects_bad_input(server: RunningServer) -> None:
    assert server.call("get_invoices", customer_id="C-404").is_error
    assert server.call("get_invoices", customer_id="C-1", status="overdue").is_error
    assert server.call("get_invoices", customer_id="C-1", date_from="01.07.2026").is_error


# --- mutations -------------------------------------------------------------------------


def test_mark_invoice_paid_uses_frozen_clock(
    server: RunningServer, conn: sqlite3.Connection
) -> None:
    invoice = server.data("mark_invoice_paid", invoice_id="INV-3")
    assert (invoice["status"], invoice["paid_at"]) == ("paid", "2026-10-14T09:30:00Z")
    row = conn.execute("SELECT status, paid_at FROM invoices WHERE id = 'INV-3'").fetchone()
    assert tuple(row) == ("paid", "2026-10-14T09:30:00Z")


def test_mark_invoice_paid_rejects_non_open(
    server: RunningServer, conn: sqlite3.Connection
) -> None:
    before = _domain_state(conn)
    for invoice_id, status in [("INV-2", "paid"), ("INV-4", "cancelled")]:
        result = server.call("mark_invoice_paid", invoice_id=invoice_id)
        assert result.is_error
        assert f"is {status}, not open" in result_text(result)
    assert server.call("mark_invoice_paid", invoice_id="INV-404").is_error
    assert _domain_state(conn) == before


def test_send_reminder_writes_to_outbox_only(
    server: RunningServer, conn: sqlite3.Connection
) -> None:
    before = _domain_state(conn)

    result = server.data("send_reminder", invoice_id="INV-3")

    assert result == {"sent": True, "invoice_id": "INV-3", "customer_id": "C-1"}
    assert _domain_state(conn) == before
    rows = [dict(r) for r in conn.execute("SELECT * FROM outbox")]
    assert len(rows) == 1
    assert rows[0]["kind"] == "reminder"
    assert json.loads(rows[0]["payload"]) == {"invoice_id": "INV-3", "customer_id": "C-1"}
    assert rows[0]["created_at"] == "2026-10-14T09:30:00Z"


def test_send_reminder_rejects_non_open(server: RunningServer, conn: sqlite3.Connection) -> None:
    for invoice_id in ("INV-2", "INV-4", "INV-404"):
        assert server.call("send_reminder", invoice_id=invoice_id).is_error
    assert conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0


def test_reset_in_place_is_visible_to_running_server(server: RunningServer) -> None:
    server.data("mark_invoice_paid", invoice_id="INV-3")

    conn = db.connect(server.db_path)
    db.clear(conn)
    db.seed(conn, {"customers": [{"id": "C-9", "name": "New Customer"}]})
    conn.close()

    assert _ids(server.data("find_customers", name="")) == ["C-9"]
