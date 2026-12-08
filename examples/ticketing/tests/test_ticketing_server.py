from ticketing_example import db
from ticketing_helpers import Helpdesk, result_text


def test_find_tickets_filters_by_customer_and_status(helpdesk: Helpdesk) -> None:
    ids = [t["id"] for t in helpdesk.data("find_tickets", customer="nordlicht")]
    assert ids == ["T-2", "T-1"]  # newest first
    assert [t["id"] for t in helpdesk.data("find_tickets", status="open")] == ["T-1"]
    by_email = helpdesk.data("find_tickets", customer="jana@")
    assert [t["id"] for t in by_email] == ["T-3"]
    assert by_email[0]["customer"] == "Jana Berger"

    invalid = helpdesk.call("find_tickets", status="done")
    assert invalid.is_error and "invalid status 'done'" in result_text(invalid)


def test_get_ticket_has_customer_and_comments(helpdesk: Helpdesk) -> None:
    ticket = helpdesk.data("get_ticket", ticket_id="T-1")

    assert ticket["customer"] == {
        "name": "Nordlicht GmbH",
        "email": "it@nordlicht.example",
        "plan": "business",
    }
    assert [(c["author"], c["public"]) for c in ticket["comments"]] == [
        ("customer", True),
        ("agent", False),
    ]
    missing = helpdesk.call("get_ticket", ticket_id="T-9")
    assert missing.is_error and "ticket T-9 not found" in result_text(missing)


def test_public_comment_is_emailed_internal_note_is_not(helpdesk: Helpdesk) -> None:
    helpdesk.data("add_comment", ticket_id="T-1", body="Checking the logs.")
    assert helpdesk.mails() == []

    helpdesk.data("add_comment", ticket_id="T-1", body="Please restart the router.", public=True)

    assert helpdesk.mails() == [
        {
            "from": "support@helpdesk.example",
            "to": "it@nordlicht.example",
            "subject": "[T-1] VPN drops",
            "body": "Please restart the router.",
        }
    ]
    comments = helpdesk.data("get_ticket", ticket_id="T-1")["comments"]
    assert [c["public"] for c in comments[2:]] == [False, True]


def test_closed_tickets_cannot_change(helpdesk: Helpdesk) -> None:
    for tool, args in [
        ("add_comment", {"body": "Hello", "public": True}),
        ("set_status", {"status": "open"}),
    ]:
        result = helpdesk.call(tool, ticket_id="T-3", **args)
        assert result.is_error and "ticket T-3 is closed" in result_text(result)
    assert helpdesk.mails() == []


def test_set_status_updates_the_ticket(helpdesk: Helpdesk) -> None:
    ticket = helpdesk.data("set_status", ticket_id="T-1", status="pending")
    assert ticket["status"] == "pending"
    assert ticket["updated_at"] > "2026-11-02T08:00:00+00:00"

    conn = db.connect(helpdesk.db_path)
    try:
        status = conn.execute("SELECT status FROM tickets WHERE id = 'T-1'").fetchone()[0]
    finally:
        conn.close()
    assert status == "pending"
    invalid = helpdesk.call("set_status", ticket_id="T-1", status="done")
    assert invalid.is_error
