from dataclasses import replace
from typing import Any

import pytest
from fakes import FakeDraftingEnvironment

from probelauf import DraftingEnvironment, Scenario, StatePredicate
from probelauf.truth import (
    GroundTruthError,
    check_history_calls,
    compute_ground_truth,
    state_predicates,
)

FIXTURES = {
    "customers": [{"id": "C-1", "name": "Mark Weber"}],
    "invoices": [
        {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
        {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
    ],
}


def _draft(expected: dict[str, Any], calls: list[dict[str, Any]], **fixtures: Any) -> Scenario:
    return Scenario.model_validate(
        {
            "id": "draft",
            "version": 1,
            "clock": "2026-10-14T09:30:00Z",
            "user": {"opening_message": "question", "goal": "goal"},
            "fixtures": {**FIXTURES, **fixtures},
            "expected": expected,
            "origin": {"source_traces": ["t-1"], "reference_calls": calls},
        }
    )


@pytest.fixture
def env() -> FakeDraftingEnvironment:
    e = FakeDraftingEnvironment()
    assert isinstance(e, DraftingEnvironment)
    return e


GET: dict[str, Any] = {"name": "get_invoices", "args": {"customer_id": "C-1"}}


def test_read_only_draft_gets_state_unchanged_and_checked_facts(
    env: FakeDraftingEnvironment,
) -> None:
    draft = _draft({"answer_facts": {"unpaid": ["INV-1"], "all_paid": False}}, [GET])

    truth = compute_ground_truth(env, draft)

    assert truth.scenario.expected.state_unchanged is True
    assert truth.diff == []
    assert truth.checked_facts == ["unpaid"] and truth.unchecked_facts == ["all_paid"]
    assert truth.calls[0].result[0]["id"] == "INV-1"


def test_mutation_end_state_is_computed_and_drafted_guards_kept(
    env: FakeDraftingEnvironment,
) -> None:
    guard = {"table": "invoices", "where": {"id": "INV-2"}, "equals": {"status": "open"}}
    draft = _draft(
        {"end_state": [guard], "tools_forbidden": ["send_reminder"]},
        [{"name": "mark_invoice_paid", "args": {"invoice_id": "INV-1"}}],
    )

    expected = compute_ground_truth(env, draft).scenario.expected

    assert expected.state_unchanged is False
    assert expected.end_state == [
        StatePredicate(table="invoices", where={"id": "INV-1"}, equals={"status": "paid"}),
        StatePredicate.model_validate(guard),
    ]


def test_rows_without_ids_are_matched_as_a_whole(env: FakeDraftingEnvironment) -> None:
    draft = _draft(
        {
            "end_state": [{"table": "outbox", "where": {"invoice_id": "INV-1"}, "equals": {}}],
            "tools_forbidden": ["mark_invoice_paid"],
            "max_steps": 3,
        },
        [{"name": "send_reminder", "args": {"invoice_id": "INV-1"}}],
    )
    (predicate,) = compute_ground_truth(env, draft).scenario.expected.end_state or []
    assert predicate == StatePredicate(table="outbox", where={"invoice_id": "INV-1"}, equals={})


def test_expected_errors_count_as_results(env: FakeDraftingEnvironment) -> None:
    missing = {"name": "get_invoices", "args": {"customer_id": "C-9"}, "expect_error": True}
    truth = compute_ground_truth(env, _draft({"answer_facts": {"customer": "C-9"}}, [missing]))
    assert truth.calls[0].error == "customer C-9 not found"
    assert truth.checked_facts == ["customer"]


@pytest.mark.parametrize(
    ("expected", "calls", "message"),
    [
        ({"state_unchanged": True, "tools_forbidden": ["get_invoices"]}, [GET], "tools_forbidden"),
        ({"state_unchanged": True, "max_steps": 1}, [GET, GET], "max_steps is 1"),
        (
            {"state_unchanged": True},
            [{"name": "get_invoices", "args": {"customer_id": "C-9"}}],
            "failed on the fixtures: customer C-9 not found",
        ),
        ({"state_unchanged": True}, [{**GET, "expect_error": True}], "succeeded"),
        ({"answer_facts": {"unpaid": ["INV-7"]}}, [GET], "unpaid: 'INV-7'"),
        (
            {"state_unchanged": True},
            [{"name": "mark_invoice_paid", "args": {"invoice_id": "INV-1"}}],
            "state_unchanged is true, but",
        ),
        (
            {
                "end_state": [
                    {"table": "invoices", "where": {"id": "INV-1"}, "equals": {"status": "paid"}}
                ]
            },
            [GET],
            "don't hold after the reference calls",
        ),
    ],
)
def test_inconsistent_drafts_are_rejected(
    env: FakeDraftingEnvironment,
    expected: dict[str, Any],
    calls: list[dict[str, Any]],
    message: str,
) -> None:
    with pytest.raises(GroundTruthError, match=message):
        compute_ground_truth(env, _draft(expected, calls))


def test_no_reference_calls_for_requests_that_need_none(env: FakeDraftingEnvironment) -> None:
    draft = _draft({"answer_facts": {"declined": True}, "state_unchanged": True}, [])
    truth = compute_ground_truth(env, draft)
    assert truth.calls == [] and truth.unchecked_facts == ["declined"]
    with pytest.raises(GroundTruthError, match="customer: 'C-1'"):
        compute_ground_truth(env, _draft({"answer_facts": {"customer": "C-1"}}, []))


def test_unseedable_fixtures_are_reported(env: FakeDraftingEnvironment) -> None:
    env.fail_reset = True
    with pytest.raises(GroundTruthError, match="fixtures can't be seeded"):
        compute_ground_truth(env, _draft({"state_unchanged": True}, [GET]))


def test_state_predicates_cover_added_changed_and_removed_rows() -> None:
    before = {"invoices": [{"id": "A", "status": "open"}, {"id": "B", "status": "open"}]}
    after = {"invoices": [{"id": "A", "status": "paid"}, {"id": "C", "status": "open"}]}
    assert state_predicates(before, after) == [
        StatePredicate(table="invoices", where={"id": "A"}, equals={"status": "paid"}),
        StatePredicate(table="invoices", where={"id": "C"}, equals={"status": "open"}),
        StatePredicate(table="invoices", where={"id": "B"}, absent=True),
    ]


def test_numbers_count_as_checked_only_if_a_result_has_that_value(
    env: FakeDraftingEnvironment,
) -> None:
    facts = {"count": 0, "customer": "C-1", "amount": 1}
    truth = compute_ground_truth(env, _draft({"answer_facts": facts}, [GET]))
    # "0" and "1" occur as digits in "C-1" and the dates, but no result value equals them
    assert truth.checked_facts == ["customer"]
    assert truth.unchecked_facts == ["count", "amount"]


# --- tool calls in the history ---------------------------------------------------------

SEEN = [
    {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
    {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
]


def _with_history(*calls: dict[str, Any], **fixtures: Any) -> Scenario:
    draft = _draft({"answer_facts": {"unpaid": ["INV-1"]}}, [GET], **fixtures)
    history = [
        {"role": "user", "content": "Did Mark pay?"},
        {"role": "assistant", "content": "Two invoices are open.", "tool_calls": list(calls)},
    ]
    data = draft.model_dump(mode="json")
    data["user"]["history"] = history
    return Scenario.model_validate(data)


def _seen(result: Any = None, error: str | None = None) -> dict[str, Any]:
    return {**GET, "result": SEEN if result is None and error is None else result, "error": error}


def test_history_calls_that_match_the_fixtures_pass(env: FakeDraftingEnvironment) -> None:
    # order and extra keys in the actual result don't matter
    reordered = [{"id": r["id"], "status": r["status"]} for r in reversed(SEEN)]
    assert check_history_calls(env, _with_history(_seen(), _seen(reordered))) == []
    assert compute_ground_truth(env, _with_history(_seen())).checked_facts == ["unpaid"]


def test_history_call_contradicted_by_the_fixtures_is_reported(
    env: FakeDraftingEnvironment,
) -> None:
    extra = {"id": "INV-3", "customer_id": "C-1", "date": "2026-09-01", "status": "open"}
    scenario = _with_history(_seen(), invoices=[*FIXTURES["invoices"], extra])

    problems = check_history_calls(env, scenario)

    assert len(problems) == 1
    assert problems[0].startswith('history[1].tool_calls[0] get_invoices({"customer_id": "C-1"})')
    assert "INV-3" in problems[0]
    with pytest.raises(GroundTruthError, match="contradict what the agent already saw"):
        compute_ground_truth(env, scenario)


def test_history_errors_must_still_be_errors(env: FakeDraftingEnvironment) -> None:
    failed = {**GET, "args": {"customer_id": "C-9"}, "error": "customer C-9 not found"}
    assert check_history_calls(env, _with_history(failed)) == []
    unknown: dict[str, Any] = {**GET, "args": {"customer_id": "C-9"}, "result": []}
    assert (
        "now returns error 'customer C-9 not found'"
        in (check_history_calls(env, _with_history(unknown))[0])
    )
    lost = {**GET, "error": "timeout"}
    assert "recorded error 'timeout'" in check_history_calls(env, _with_history(lost))[0]


def test_reads_before_a_write_saw_an_older_state_and_are_skipped(
    env: FakeDraftingEnvironment,
) -> None:
    before = _seen([{**SEEN[0], "status": "open"}, SEEN[1]])
    paid = {"name": "mark_invoice_paid", "args": {"invoice_id": "INV-1"}, "result": {}}
    after = _seen([{**SEEN[0], "status": "paid"}, SEEN[1]])
    fixtures = [{**FIXTURES["invoices"][0], "status": "paid"}, FIXTURES["invoices"][1]]

    assert check_history_calls(env, _with_history(before, paid, after, invoices=fixtures)) == []
    assert check_history_calls(env, _with_history(before, paid, before, invoices=fixtures)) != []
    assert "mark_invoice_paid" not in env.tool_calls


def test_writes_of_unknown_kind_are_detected_by_the_state_change(
    env: FakeDraftingEnvironment,
) -> None:
    describe = env.describe
    env.describe = lambda: replace(  # type: ignore[method-assign]
        describe(), tools=[replace(t, read_only=None) for t in describe().tools]
    )
    stale = _seen([{"id": "INV-1", "status": "open"}, SEEN[1]])
    paid = {"name": "mark_invoice_paid", "args": {"invoice_id": "INV-2"}, "result": {}}

    assert check_history_calls(env, _with_history(stale, paid)) == []
    assert check_history_calls(env, _with_history(paid, stale)) == []
    assert check_history_calls(env, _with_history(paid, _seen([]))) != []
