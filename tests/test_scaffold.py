import re
from typing import Any

import pytest

from probelauf import parse_trace
from probelauf.core.adapters import EnvironmentDescription, ToolSpec
from probelauf.core.toolcall import ToolCall
from probelauf.drafting.exceptions import ScaffoldError
from probelauf.drafting.scaffold import build_scaffold, guess_fixtures

DESCRIPTION = EnvironmentDescription(
    tools=[
        ToolSpec("get_invoices", "", read_only=True),
        ToolSpec("mark_invoice_paid", "", read_only=False),
    ],
    tables={
        "customers": ["id", "name", "email"],
        "invoices": ["id", "customer_id", "date", "status", "paid_at"],
    },
)
OPEN = {"id": "INV-1", "customer_id": "C-1", "date": "2026-10-01", "status": "open"}
PAID = {**OPEN, "status": "paid", "paid_at": "2026-10-14T09:30:00Z"}


def _call(name: str, result: Any = None, error: str | None = None, **args: Any) -> dict[str, Any]:
    return {"name": name, "args": args, "result": result, "error": error}


TRACE = parse_trace(
    {
        "id": "t-1",
        "timestamp": "2026-10-14T09:30:00+00:00",
        "consent": True,
        "turns": [
            {"role": "user", "content": "Markus paid INV-1."},
            {"role": "user", "content": "Please mark it."},
            {
                "role": "assistant",
                "content": "Marked as paid.",
                "tool_calls": [_call("mark_invoice_paid", PAID, invoice_id="INV-1")],
            },
            {"role": "user", "content": "Anything open?"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    _call("get_invoices", [PAID, {"id": "C-1", "name": "Markus"}]),
                    _call("mark_invoice_paid", {**PAID, "status": "cancelled"}),
                ],
            },
        ],
    },
    "test",
)


def test_scaffold_of_a_later_turn() -> None:
    scaffold = build_scaffold(TRACE, 4, DESCRIPTION)
    assert scaffold.clock == "2026-10-14T09:30:00Z"
    assert [(m.role, m.content) for m in scaffold.history] == [
        ("user", "Markus paid INV-1.\n\nPlease mark it."),
        ("assistant", "Marked as paid."),
    ]
    assert scaffold.opening_message == "Anything open?"
    # the paid version from turn 2 and the read before the write in turn 4; not the write
    assert scaffold.fixtures == {
        "invoices": [PAID],
        "customers": [{"id": "C-1", "name": "Markus"}],
    }
    assert [c.name for c in scaffold.tested_calls] == ["get_invoices", "mark_invoice_paid"]


def test_scaffold_of_the_first_turn_merges_the_user_messages() -> None:
    scaffold = build_scaffold(TRACE, 2, DESCRIPTION)
    assert scaffold.history == []
    assert scaffold.opening_message == "Markus paid INV-1.\n\nPlease mark it."
    assert scaffold.fixtures == {}


def test_cut_must_be_an_assistant_turn() -> None:
    with pytest.raises(ScaffoldError, match="isn't an assistant turn"):
        build_scaffold(TRACE, 3, DESCRIPTION)


def test_rows_are_mapped_to_the_best_matching_table() -> None:
    calls = [
        ToolCall(name="x", result={"invoices": [OPEN], "total": 3}),
        ToolCall(name="x", result={"id": "C-2", "name": "Anna", "vip": True, "x": 1}),
        ToolCall(name="x", result={"sent": True, "invoice_id": "INV-1"}),
        ToolCall(name="x", result=[{"id": "C-3", "name": "Jo", "email": "jo@x"}]),
        ToolCall(name="x", error="boom", result=[OPEN]),
    ]
    assert guess_fixtures(calls, DESCRIPTION.tables) == {
        "invoices": [OPEN],
        "customers": [{"id": "C-3", "name": "Jo", "email": "jo@x"}],
    }


def test_history_keeps_the_tool_calls_of_earlier_turns() -> None:
    scaffold = build_scaffold(TRACE, 4, DESCRIPTION)
    calls = scaffold.history[1].tool_calls
    assert [(c.name, c.args, c.result) for c in calls] == [
        ("mark_invoice_paid", {"invoice_id": "INV-1"}, PAID)
    ]
    assert scaffold.history[0].tool_calls == []


def test_tool_calls_of_an_empty_assistant_turn_go_to_the_next_reply() -> None:
    lookup = _call("get_invoices", [OPEN], customer_id="C-1")
    trace = parse_trace(
        {
            "id": "t-2",
            "timestamp": "2026-10-14T09:30:00+00:00",
            "consent": True,
            "turns": [
                {"role": "user", "content": "Anything open?"},
                {"role": "assistant", "content": "", "tool_calls": [lookup]},
                {"role": "assistant", "content": "INV-1 is open."},
                {"role": "user", "content": "Mark it paid."},
                {"role": "assistant", "content": "Done."},
            ],
        },
        "test",
    )
    scaffold = build_scaffold(trace, 4, DESCRIPTION)
    assert [(m.role, m.content) for m in scaffold.history] == [
        ("user", "Anything open?"),
        ("assistant", "INV-1 is open."),
    ]
    assert [c.name for c in scaffold.history[1].tool_calls] == ["get_invoices"]


class _Builder:
    def __init__(self, fixtures: Any = None, error: Exception | None = None) -> None:
        self.fixtures, self.error = fixtures, error
        self.received: list[list[str]] = []

    def fixtures_from_calls(self, calls: list[ToolCall]) -> Any:
        self.received.append([c.name for c in calls])
        if self.error is not None:
            raise self.error
        return self.fixtures


def test_the_environment_builds_the_fixtures_from_the_calls_before_the_cut() -> None:
    builder = _Builder({"customers": [{"id": "C-9", "name": "Built"}], "invoices": []})
    scaffold = build_scaffold(TRACE, 4, DESCRIPTION, builder)
    # the write in turn 2 and the read before the write in turn 4
    assert builder.received == [["mark_invoice_paid", "get_invoices"]]
    assert scaffold.fixtures == {"customers": [{"id": "C-9", "name": "Built"}]}


def test_a_builder_returning_none_falls_back_to_guessing() -> None:
    scaffold = build_scaffold(TRACE, 4, DESCRIPTION, _Builder(None))
    assert scaffold.fixtures == build_scaffold(TRACE, 4, DESCRIPTION).fixtures


@pytest.mark.parametrize(
    ("builder", "message"),
    [
        (
            _Builder(error=KeyError("customer")),
            "fixtures_from_calls raised for trace t-1: KeyError",
        ),
        (_Builder({"orders": [{"id": "O-1"}]}), "unknown table 'orders'"),
        (_Builder({"customers": [{"id": "C-1", "vip": True}]}), "unknown column(s) in customers"),
    ],
)
def test_a_failing_builder_is_a_scaffold_error(builder: _Builder, message: str) -> None:
    with pytest.raises(ScaffoldError, match=re.escape(message)):
        build_scaffold(TRACE, 4, DESCRIPTION, builder)
