import copy
from typing import Any

import pytest
from fakes import FakeDraftingEnvironment, FakeDraftModel

from probelauf import parse_trace, select_cut
from probelauf.config import AgentConfig
from probelauf.cut import Cut
from probelauf.draft import (
    DraftInputs,
    DraftModel,
    build_messages,
    draft_scenario,
    render_trace,
    unique_id,
)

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
                    {"name": "get_invoices", "args": {"customer_id": "C-1"}, "result": ["..."]}
                ],
                "feedback": {"rating": "negative", "comment": "INV-2 is from July"},
            },
        ],
    },
    "test",
)
CUT = select_cut(TRACE)
POLICY = AgentConfig("baseline", {"system_prompt": "Only report the asked time window."}, "x")
INPUTS = DraftInputs(FakeDraftingEnvironment().describe(), POLICY, ["too many distractors"])
PROPOSAL: dict[str, Any] = {
    "cut_turn": 1,
    "archetype": "read_only",
    "reasoning": "The agent ignored the window.",
    "slug": "Payment check: date window",
    "opening_message": "Did Mark Weber pay everything since August?",
    "goal": "Know what's unpaid",
    "fixtures": {
        "customers": [{"id": "C-1", "name": "Mark Weber"}],
        "invoices": [
            {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
            {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
        ],
    },
    "expected": {"answer_facts": {"unpaid": ["INV-1"]}, "tools_forbidden": ["send_reminder"]},
    "reference_calls": [{"name": "get_invoices", "args": {"customer_id": "C-1"}}],
}


def _with(**changes) -> dict[str, Any]:
    return {**copy.deepcopy(PROPOSAL), **changes}


def _draft(replies: list[Any], cut: Cut | None = CUT, retries: int = 2, taken=frozenset()):
    model = FakeDraftModel(replies)
    assert isinstance(model, DraftModel) and cut is not None
    env = FakeDraftingEnvironment()
    env.setup()
    result = draft_scenario(
        TRACE, cut, INPUTS, model, env, taken_ids=set(taken), max_retries=retries
    )
    return result, model


def test_valid_proposal_becomes_a_scenario_with_origin_and_ground_truth() -> None:
    result, model = _draft([PROPOSAL], taken={"payment-check-date-window-001"})

    scenario = result.scenario
    assert scenario is not None and result.attempts == 1 and result.errors == []
    assert scenario.id == "payment-check-date-window-002"
    assert scenario.clock.isoformat() == "2026-10-14T09:30:00+00:00"
    assert scenario.expected.state_unchanged is True
    assert scenario.origin is not None
    assert (scenario.origin.source_traces, scenario.origin.cut_turn) == (["t-7"], 1)
    assert result.truth is not None and result.truth.checked_facts == ["unpaid"]
    assert result.proposal is not None and result.proposal.archetype == "read_only"


def test_errors_go_back_to_the_model_until_the_draft_is_valid() -> None:
    wrong_fact = _with(expected={"answer_facts": {"unpaid": ["INV-9"]}})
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
        (_with(cut_turn=0), "cut_turn must be 1"),
        (_with(history=[{"role": "user", "content": "hi"}]), "must end with an assistant"),
        (_with(fixtures={"customers": []}), "failed on the fixtures"),
        ({"slug": "x"}, "doesn't match the schema"),
    ],
)
def test_invalid_proposals_are_rejected_with_a_reason(proposal, message) -> None:
    result, model = _draft([proposal], retries=1)
    assert result.scenario is None and result.attempts == 2 and len(model.calls) == 2
    assert message in result.errors[0]


def test_drafter_picks_the_cut_when_the_trace_is_rated_as_a_whole() -> None:
    free = Cut(None, "negative", "drafter picks")
    assert _draft([_with(cut_turn=0)], cut=free, retries=0)[0].errors == [
        "cut_turn 0 isn't an assistant turn; choose one of [1]"
    ]
    assert _draft([PROPOSAL], cut=free)[0].scenario is not None


def test_prompt_contains_policy_tools_trace_and_rejections() -> None:
    system, user = build_messages(TRACE, CUT, INPUTS)
    assert "Never copy the agent's" in system["content"]
    text = user["content"]
    assert "Only report the asked time window." in text
    assert '"name": "get_invoices"' in text
    assert '[1] assistant (feedback: negative ("INV-2 is from July")):' in text
    assert "The turn under test is [1]" in text
    assert "- too many distractors" in text


def test_render_trace_shows_errors() -> None:
    trace = TRACE.model_copy(
        update={
            "turns": [
                TRACE.turns[0],
                TRACE.turns[1].model_copy(
                    update={
                        "tool_calls": [
                            TRACE.turns[1]
                            .tool_calls[0]
                            .model_copy(update={"error": "boom", "result": None})
                        ]
                    }
                ),
            ]
        }
    )
    assert 'tool get_invoices({"customer_id": "C-1"}) -> error: boom' in render_trace(trace)


def test_unique_id() -> None:
    assert unique_id("Invoice Check!", set()) == "invoice-check-001"
    assert unique_id("invoice-check-001", {"invoice-check-001"}) == "invoice-check-002"
    assert unique_id("???", set()) == "draft-001"
