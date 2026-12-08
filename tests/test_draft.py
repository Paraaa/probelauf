import copy
from typing import Any

import pytest
from fakes import FakeDraftingEnvironment, FakeDraftModel

from probelauf import DraftResult, Trace, parse_trace, select_cut
from probelauf.drafting.constants import RECORDED
from probelauf.drafting.cut import Cut
from probelauf.drafting.draft import (
    DraftInputs,
    DraftModel,
    build_messages,
    draft_scenario,
    merge_fixtures,
    reference_dates,
    render_trace,
    unique_id,
)
from probelauf.drafting.scaffold import build_scaffold
from probelauf.project.config import AgentConfig

INVOICES = [
    {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
    {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
]
TRACE = parse_trace(
    {
        "id": "t-7",
        "timestamp": "2026-10-14T09:30:00Z",
        "consent": True,
        "turns": [
            {"role": "user", "content": "Did Mark Weber pay everything since August?"},
            {
                "role": "assistant",
                "content": "INV-1 and INV-2 are open.",
                "tool_calls": [
                    {"name": "get_invoices", "args": {"customer_id": "C-1"}, "result": INVOICES}
                ],
                "feedback": {"rating": "negative", "comment": "INV-2 is from July"},
            },
        ],
    },
    "test",
)


def _cut(trace: Trace) -> Cut:
    """Select the trace's cut, failing the test if there is none."""
    cut = select_cut(trace)
    assert cut is not None
    return cut


CUT = _cut(TRACE)
POLICY = AgentConfig("baseline", {"system_prompt": "Only report the asked time window."}, "x")
INPUTS = DraftInputs(FakeDraftingEnvironment().describe(), POLICY, ["too many distractors"])
PROPOSAL: dict[str, Any] = {
    "reasoning": "The agent ignored the window.",
    "slug": "Payment check: date window",
    "goal": "Know what's unpaid since August",
    "archetype": "read_only",
    "reference_calls": [{"name": "get_invoices", "args": {"customer_id": "C-1"}}],
    "answer_facts": {"unpaid": ["INV-1"], "all_paid": False},
    "extra_fixtures": {"customers": [{"id": "C-1", "name": "Mark Weber"}]},
}


def _with(**changes: Any) -> dict[str, Any]:
    return {**copy.deepcopy(PROPOSAL), **changes}


def _draft(
    replies: list[Any],
    cut: Cut | None = CUT,
    retries: int = 2,
    taken: set[str] | frozenset[str] = frozenset(),
    trace: Trace = TRACE,
) -> tuple[DraftResult, FakeDraftModel]:
    model = FakeDraftModel(replies)
    assert isinstance(model, DraftModel) and cut is not None
    env = FakeDraftingEnvironment()
    env.setup()
    result = draft_scenario(
        trace, cut, INPUTS, model, env, taken_ids=set(taken), max_retries=retries
    )
    return result, model


def test_scaffold_and_proposal_become_a_scenario() -> None:
    result, _ = _draft([PROPOSAL], taken={"payment-check-date-window-001"})

    scenario = result.scenario
    assert scenario is not None and result.attempts == 1 and result.errors == []
    assert scenario.id == "payment-check-date-window-002"
    assert scenario.user.opening_message == "Did Mark Weber pay everything since August?"
    assert scenario.user.goal == "Know what's unpaid since August"
    assert scenario.fixtures == {
        "invoices": INVOICES,
        "customers": [{"id": "C-1", "name": "Mark Weber"}],
    }
    expected = scenario.expected
    assert expected.state_unchanged is True
    assert expected.answer_facts == {"unpaid": ["INV-1"], "all_paid": False}
    assert expected.tools_forbidden == ["mark_invoice_paid", "send_reminder"]
    assert expected.max_steps == 3
    assert scenario.origin is not None
    assert (scenario.origin.source_traces, scenario.origin.cut_turn) == (["t-7"], 1)
    assert result.truth is not None and result.truth.checked_facts == ["unpaid"]
    assert result.proposal is not None and result.proposal.cut_turn == 1


def test_mutation_forbids_only_the_unused_writing_tools() -> None:
    proposal = _with(
        reference_calls=[{"name": "mark_invoice_paid", "args": {"invoice_id": "INV-1"}}],
        answer_facts=None,
        guards=[{"table": "invoices", "where": {"id": "INV-2"}, "equals": {"status": "open"}}],
    )
    scenario = _draft([proposal])[0].scenario
    assert scenario is not None
    expected = scenario.expected
    assert expected.state_unchanged is False
    assert [p.where for p in expected.end_state or []] == [{"id": "INV-1"}, {"id": "INV-2"}]
    assert expected.tools_forbidden == ["send_reminder"]


def test_errors_go_back_to_the_model_until_the_draft_is_valid() -> None:
    wrong_fact = _with(answer_facts={"unpaid": ["INV-9"]})
    result, model = _draft(["not json", wrong_fact, PROPOSAL])

    assert result.scenario is not None and result.attempts == 3
    assert "isn't valid JSON" in result.errors[0]
    assert "unpaid: 'INV-9'" in result.errors[1]
    retry = model.calls[2]
    assert retry[-2] == {"role": "assistant", "content": model.replies[1]}
    assert retry[-1]["content"].startswith("That draft was rejected: expected answer_facts")


@pytest.mark.parametrize(
    ("proposal", "message"),
    [
        (_with(extra_fixtures={"orders": [{"id": "O-1"}]}), "unknown table 'orders'"),
        (
            _with(extra_fixtures={"customers": [{"id": "C-1", "vip": True}]}),
            "unknown column(s) in customers: vip",
        ),
        (
            _with(reference_calls=[{"name": "get_invoices", "args": {"customer_id": "C-9"}}]),
            "failed on the fixtures",
        ),
        ({"slug": "x"}, "doesn't match the schema"),
        (_with(answer_facts={"unpaid": {"id": "INV-1"}}), "doesn't match the schema"),
        (_with(answer_facts=None), "an agent that does nothing passes"),
    ],
)
def test_invalid_proposals_are_rejected_with_a_reason(proposal: Any, message: str) -> None:
    result, model = _draft([proposal], retries=1)
    assert result.scenario is None and result.attempts == 2 and len(model.calls) == 2
    assert message in result.errors[0]


def test_drafter_picks_the_cut_when_the_trace_is_rated_as_a_whole() -> None:
    free = Cut(None, "negative", "drafter picks")
    assert _draft([_with(cut_turn=0)], cut=free, retries=0)[0].errors == [
        "cut_turn 0 isn't an assistant turn; choose one of [1]"
    ]
    result, model = _draft([_with(cut_turn=1)], cut=free)
    assert result.scenario is not None and result.scenario.fixtures["invoices"] == INVOICES
    assert "## Turn under test" in model.calls[0][1]["content"]


def test_positive_writing_turn_needs_no_model() -> None:
    trace = parse_trace(
        {
            "id": "t-8",
            "timestamp": "2026-10-14T09:30:00Z",
            "consent": True,
            "turns": [
                {"role": "user", "content": "Mark INV-1 as paid."},
                {
                    "role": "assistant",
                    "content": "Done.",
                    "tool_calls": [
                        {
                            "name": "get_invoices",
                            "args": {"customer_id": "C-1"},
                            "result": INVOICES,
                        },
                        {
                            "name": "mark_invoice_paid",
                            "args": {"invoice_id": "INV-1"},
                            "result": {},
                        },
                    ],
                    "feedback": {"rating": "positive"},
                },
            ],
        },
        "test",
    )
    cut = _cut(trace)
    model = FakeDraftModel([PROPOSAL])
    env = FakeDraftingEnvironment()
    # the scaffold has the invoices but no customer, so get_invoices fails: the model is asked
    result = draft_scenario(trace, cut, INPUTS, model, env, taken_ids=set())
    assert result.model == "fake-drafter" and len(model.calls) == 1
    assert result.errors[0].startswith("recorded calls aren't enough, asking the drafter: ")

    with_customer = trace.model_copy(
        update={
            "turns": [
                trace.turns[0],
                trace.turns[1].model_copy(
                    update={
                        "tool_calls": [
                            trace.turns[1]
                            .tool_calls[0]
                            .model_copy(
                                update={"result": [*INVOICES, {"id": "C-1", "name": "Mark Weber"}]}
                            ),
                            trace.turns[1].tool_calls[1],
                        ]
                    }
                ),
            ]
        }
    )
    model = FakeDraftModel([PROPOSAL])
    result = draft_scenario(with_customer, cut, INPUTS, model, env, taken_ids=set())
    assert result.model == RECORDED and result.attempts == 0 and model.calls == []
    scenario = result.scenario
    assert scenario is not None and scenario.id == "mark-invoice-paid-001"
    assert scenario.expected.end_state is not None
    assert scenario.expected.end_state[0].equals == {"status": "paid"}
    assert scenario.expected.tools_forbidden == ["send_reminder"]


def test_prompt_contains_policy_tools_dates_trace_scaffold_and_rejections() -> None:
    scaffold = build_scaffold(TRACE, 1, INPUTS.description)
    system, user = build_messages(TRACE, CUT, scaffold, INPUTS)
    assert "Never copy its reply" in system.content
    text = user.content
    assert "Only report the asked time window." in text
    assert '"name": "get_invoices"' in text and '"writes": true' in text
    assert "- 3 months ago: 2026-07-14" in text
    assert '[1] assistant (feedback: negative ("INV-2 is from July")):' in text
    assert "## Scaffold\n\nThe turn under test is [1]" in text and "INV-2" in text
    assert "- too many distractors" in text


def test_reference_dates() -> None:
    dates = reference_dates("2026-03-31T09:00:00Z")
    assert dates["1 month ago"] == "2026-02-28"
    assert dates["3 months ago"] == "2025-12-31"
    assert dates["start of last month"] == "2026-02-01"
    assert dates["end of last month"] == "2026-02-28"


def test_merge_fixtures_replaces_rows_by_id() -> None:
    base = {"invoices": [{"id": "INV-1", "status": "open"}]}
    merged = merge_fixtures(
        base, {"invoices": [{"id": "INV-1", "status": "paid"}, {"id": "INV-3"}]}
    )
    assert merged == {"invoices": [{"id": "INV-1", "status": "paid"}, {"id": "INV-3"}]}
    assert base == {"invoices": [{"id": "INV-1", "status": "open"}]}


def test_render_trace_shows_errors() -> None:
    call = TRACE.turns[1].tool_calls[0].model_copy(update={"error": "boom", "result": None})
    trace = TRACE.model_copy(
        update={"turns": [TRACE.turns[0], TRACE.turns[1].model_copy(update={"tool_calls": [call]})]}
    )
    assert 'tool get_invoices({"customer_id": "C-1"}) -> error: boom' in render_trace(trace)


def test_unique_id() -> None:
    assert unique_id("Invoice Check!", set()) == "invoice-check-001"
    assert unique_id("invoice-check-001", {"invoice-check-001"}) == "invoice-check-002"
    assert unique_id("???", set()) == "draft-001"
