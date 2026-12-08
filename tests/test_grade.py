from pathlib import Path
from typing import Any

import pytest
from fakes import FakeAgent, FakeEnvironment, FakeExtractor

from probelauf import (
    AgentTurn,
    Check,
    HistoryMessage,
    Scenario,
    Snapshot,
    StatePredicate,
    ToolCall,
    load_run,
    load_scenario,
)
from probelauf.project.config import AgentConfig, load_project
from probelauf.running.exceptions import ExtractionError
from probelauf.running.grade import (
    check_end_state,
    check_max_steps,
    check_state_unchanged,
    check_tools_forbidden,
    diff_snapshots,
    grade,
    values_equal,
)
from probelauf.running.run import run_scenarios

EXAMPLE = load_scenario(Path(__file__).parent / "data" / "scenarios" / "example-001.yaml")

BEFORE = {
    "customers": [{"id": "C-1", "name": "Mark Weber"}, {"id": "C-2", "name": "Anna Schmidt"}],
    "invoices": [
        {"id": "INV-1", "customer_id": "C-1", "status": "open", "paid_at": None},
        {"id": "INV-2", "customer_id": "C-1", "status": "open", "paid_at": None},
    ],
    "outbox": [],
}


def _detail(check: Check) -> str:
    """The check's detail, which every failing check has."""
    assert check.detail is not None
    return check.detail


def _after(**changes: Any) -> Snapshot:
    """A deep copy of BEFORE with some tables replaced."""
    import copy

    after = copy.deepcopy(BEFORE)
    after.update(changes)
    return after


def _turn(*names: str) -> AgentTurn:
    return AgentTurn("Reply.", [ToolCall(name=n, args={"invoice_id": "INV-1"}) for n in names])


def _scenario(**expected: Any) -> Scenario:
    return EXAMPLE.model_copy(update={"expected": EXAMPLE.expected.model_validate(expected)})


# --- grade -----------------------------------------------------------------------------


def test_grade_produces_only_the_defined_checks_in_order() -> None:
    extractor = FakeExtractor()
    checks = grade(EXAMPLE, _turn("get_invoices"), BEFORE, BEFORE, extractor)
    assert [c.name for c in checks] == [
        "answer_facts",
        "state_unchanged",
        "tools_forbidden",
        "max_steps",
    ]
    assert all(c.passed for c in checks)
    assert extractor.calls == [
        (EXAMPLE.user.opening_message, "Reply.", EXAMPLE.expected.answer_facts)
    ]


def test_grade_skips_unset_max_steps() -> None:
    assert grade(_scenario(state_unchanged=True), _turn(), BEFORE, BEFORE) == [
        check_state_unchanged(BEFORE, BEFORE)
    ]


def test_answer_facts_without_extractor_fails_loudly() -> None:
    with pytest.raises(ExtractionError, match="no fact extractor"):
        grade(_scenario(answer_facts={"unpaid": ["INV-1"]}), _turn(), BEFORE, BEFORE)


def test_answer_facts_failure_and_extracted_data() -> None:
    wrong = FakeExtractor({"unpaid": ["INV-1043", "INV-1022"], "all_paid": False})
    (facts,) = grade(
        _scenario(answer_facts={"unpaid": ["INV-1043"], "all_paid": False}),
        _turn(),
        BEFORE,
        BEFORE,
        wrong,
    )
    assert not facts.passed
    assert facts.detail == "unpaid: expected {INV-1043}, got {INV-1022, INV-1043}"
    assert facts.data is not None
    assert facts.data.extracted == {"unpaid": ["INV-1043", "INV-1022"], "all_paid": False}


def test_grade_end_state_names_each_predicate() -> None:
    scenario = _scenario(
        end_state=[
            {"table": "invoices", "where": {"id": "INV-1"}, "equals": {"status": "paid"}},
            {"table": "outbox", "where": {"kind": "reminder"}, "absent": True},
        ]
    )
    after = _after(invoices=[{**BEFORE["invoices"][0], "status": "paid"}, BEFORE["invoices"][1]])
    checks = grade(scenario, _turn(), BEFORE, after)
    assert [(c.name, c.passed) for c in checks] == [("end_state[0]", True), ("end_state[1]", True)]


# --- state_unchanged -------------------------------------------------------------------


def test_state_unchanged_passes() -> None:
    assert check_state_unchanged(BEFORE, _after()).passed


def test_state_unchanged_diff_text() -> None:
    after = _after(
        invoices=[
            {**BEFORE["invoices"][0], "status": "paid", "paid_at": "2026-10-14T09:30:00Z"},
            BEFORE["invoices"][1],
        ],
        customers=[BEFORE["customers"][0], {"id": "C-3", "name": "New Customer"}],
        outbox=[{"kind": "reminder", "payload": {"invoice_id": "INV-2"}}],
    )

    check = check_state_unchanged(BEFORE, after)

    assert not check.passed
    assert _detail(check).splitlines() == [
        '- customers[C-2]: {"id": "C-2", "name": "Anna Schmidt"}',
        '+ customers[C-3]: {"id": "C-3", "name": "New Customer"}',
        "invoices[INV-1] paid_at: null → '2026-10-14T09:30:00Z', status: 'open' → 'paid'",
        '+ outbox[0]: {"kind": "reminder", "payload": {"invoice_id": "INV-2"}}',
    ]


def test_state_unchanged_diff_for_tables_and_columns() -> None:
    before = {"a": [{"id": 1, "x": 1}], "gone": [{"id": 1}]}
    after = {"a": [{"id": 1, "y": 2}], "new": []}
    assert diff_snapshots(before, after) == [
        "a[1] x: 1 → null, y: null → 2",
        "- table gone (1 row(s))",
        "+ table new (0 row(s))",
    ]


def test_state_unchanged_diff_is_truncated() -> None:
    after = _after(outbox=[{"kind": "reminder", "n": n} for n in range(25)])
    detail = _detail(check_state_unchanged(BEFORE, after))
    assert len(detail.splitlines()) == 21
    assert detail.endswith("… 5 more change(s)")


def test_state_unchanged_ignores_int_float_but_not_bool_int() -> None:
    assert check_state_unchanged({"t": [{"id": 1, "v": 1}]}, {"t": [{"id": 1, "v": 1.0}]}).passed
    assert not check_state_unchanged(
        {"t": [{"id": 1, "v": 1}]}, {"t": [{"id": 1, "v": True}]}
    ).passed


# --- end_state -------------------------------------------------------------------------


def _predicate(**kwargs: Any) -> StatePredicate:
    return StatePredicate.model_validate(kwargs)


def test_end_state_equals_passes_and_fails_on_values() -> None:
    predicate = _predicate(table="invoices", where={"id": "INV-1"}, equals={"status": "paid"})
    paid = _after(invoices=[{**BEFORE["invoices"][0], "status": "paid"}])
    assert check_end_state(predicate, paid, "end_state[0]").passed

    check = check_end_state(predicate, BEFORE, "end_state[0]")
    assert not check.passed
    assert check.detail == "invoices where {\"id\": \"INV-1\"}: status: expected 'paid', got 'open'"


def test_end_state_equals_needs_exactly_one_match() -> None:
    predicate = _predicate(
        table="invoices", where={"customer_id": "C-1"}, equals={"status": "open"}
    )
    check = check_end_state(predicate, BEFORE, "end_state[0]")
    assert not check.passed
    assert "expected exactly 1 row in invoices" in _detail(check) and "found 2: " in _detail(check)

    none = _predicate(table="invoices", where={"id": "INV-9"}, equals={"status": "open"})
    assert _detail(check_end_state(none, BEFORE, "x")).endswith("found 0")


def test_end_state_hints_unknown_columns_and_tables() -> None:
    typo = _predicate(table="invoices", where={"invoice_id": "INV-1"}, equals={"status": "open"})
    assert "(unknown column(s): invoice_id)" in _detail(check_end_state(typo, BEFORE, "x"))

    empty = _predicate(table="outbox", where={"invoice_id": "INV-1"}, equals={})
    detail = _detail(check_end_state(empty, {**BEFORE, "outbox": []}, "x"))
    assert detail.endswith("found 0 (the table is empty)") and "unknown" not in detail

    missing_column = _predicate(table="invoices", where={"id": "INV-1"}, equals={"total": 5})
    assert "total: expected 5, got <missing>" in _detail(
        check_end_state(missing_column, BEFORE, "x")
    )

    table = _predicate(table="payments", where={"id": "P-1"}, equals={"amount": 5})
    check = check_end_state(table, BEFORE, "x")
    assert not check.passed and "table 'payments' not in snapshot" in _detail(check)
    assert check_end_state(_predicate(table="payments", where={}, absent=True), BEFORE, "x").passed


def test_end_state_absent() -> None:
    predicate = _predicate(table="outbox", where={"kind": "reminder"}, absent=True)
    assert check_end_state(predicate, BEFORE, "x").passed

    sent = _after(outbox=[{"kind": "reminder", "payload": {"invoice_id": "INV-1"}}])
    check = check_end_state(predicate, sent, "x")
    assert not check.passed
    assert _detail(check).startswith(
        'expected no row in outbox where {"kind": "reminder"}, found 1'
    )


def test_end_state_value_comparison() -> None:
    rows = {"t": [{"id": 1, "amount": 100, "flag": True}]}
    assert check_end_state(
        _predicate(table="t", where={"id": 1.0}, equals={"amount": 100.0}), rows, "x"
    ).passed
    assert not check_end_state(
        _predicate(table="t", where={"id": 1}, equals={"flag": 1}), rows, "x"
    ).passed
    assert not check_end_state(
        _predicate(table="t", where={"id": "1"}, equals={"amount": 100}), rows, "x"
    ).passed


# --- tools_forbidden and max_steps -----------------------------------------------------


def test_tools_forbidden() -> None:
    assert check_tools_forbidden(_turn("get_invoices"), ["send_reminder"]).passed
    check = check_tools_forbidden(
        _turn("get_invoices", "send_reminder", "send_reminder"), ["send_reminder"]
    )
    assert not check.passed
    assert check.detail == (
        'send_reminder({"invoice_id": "INV-1"}), send_reminder({"invoice_id": "INV-1"})'
    )


def test_max_steps() -> None:
    assert check_max_steps(_turn("a", "b"), 2).detail == "2 ≤ 2"
    check = check_max_steps(_turn("a", "b", "c"), 2)
    assert (check.passed, check.detail) == (False, "3 > 2")


@pytest.mark.parametrize(
    ("a", "b", "equal"),
    [
        (1, 1.0, True),
        (True, True, True),
        (True, 1, False),
        (0, False, False),
        ("1", 1, False),
        (None, None, True),
        ({"a": [1, 2.0]}, {"a": [1.0, 2]}, True),
        ([1, 2], [2, 1], False),
    ],
)
def test_values_equal(a: Any, b: Any, equal: bool) -> None:
    assert values_equal(a, b) is equal


# --- runner integration ----------------------------------------------------------------


def test_runner_uses_grade_by_default(tmp_path: Path) -> None:
    (tmp_path / ".probelauf").mkdir()
    (tmp_path / ".probelauf" / "probelauf.toml").write_text(
        '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    )
    project = load_project(tmp_path)

    def remind(env: FakeEnvironment) -> AgentTurn:
        env.tables.setdefault("outbox", []).append({"kind": "reminder"})
        return AgentTurn("Sent.", [ToolCall(name="send_reminder", args={"invoice_id": "INV-1043"})])

    env = FakeEnvironment()
    agent = FakeAgent({EXAMPLE.user.opening_message: remind}, env=env)
    run_id = run_scenarios(
        env,
        agent,
        AgentConfig(name="c", data={}, sha256="x"),
        [EXAMPLE],
        runs_dir=project.runs_dir,
        benchmark="draft",
        k=1,
        extractor=FakeExtractor(),
        out=lambda _: None,
    )

    (result,) = load_run(project, run_id).results
    assert result.status == "fail"
    assert {c.name: c.passed for c in result.checks} == {
        "answer_facts": True,
        "state_unchanged": False,
        "tools_forbidden": False,
        "max_steps": True,
    }


def test_extractor_question_includes_the_history() -> None:
    user = EXAMPLE.user.model_copy(
        update={
            "history": [
                HistoryMessage(role="user", content="Did Mark pay?"),
                HistoryMessage(role="assistant", content="Which Mark?"),
            ],
            "opening_message": "Mark Weber",
        }
    )
    extractor = FakeExtractor()
    grade(EXAMPLE.model_copy(update={"user": user}), _turn(), BEFORE, BEFORE, extractor)
    assert extractor.calls[0][0] == "user: Did Mark pay?\nassistant: Which Mark?\nuser: Mark Weber"
