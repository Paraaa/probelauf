"""Property tests for drafting: where a trace is cut."""

from datetime import UTC, datetime

from hypothesis import given
from hypothesis import strategies as st

from probelauf import Feedback, Trace, TraceTurn, select_cut

feedback = st.none() | st.builds(Feedback, rating=st.sampled_from(["positive", "negative"]))


@st.composite
def traces(draw: st.DrawFn) -> Trace:
    """Valid traces: user first, at least one assistant turn, feedback on assistant turns only."""
    turns = [TraceTurn(role="user", content="hi")]
    for _ in range(draw(st.integers(1, 6))):
        if draw(st.booleans()):
            turns.append(TraceTurn(role="user", content="more"))
        turns.append(TraceTurn(role="assistant", content="ok", feedback=draw(feedback)))
    return Trace(
        id="t-1",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        consent=True,
        turns=turns,
        feedback=draw(feedback),
    )


@given(traces())
def test_the_cut_is_never_after_the_first_negative_turn(trace: Trace) -> None:
    cut = select_cut(trace)
    negative = [
        i for i, t in enumerate(trace.turns) if t.feedback and t.feedback.rating == "negative"
    ]
    if negative:
        assert cut is not None and cut.turn == negative[0] and cut.rating == "negative"


@given(traces())
def test_the_cut_is_an_assistant_turn_and_needs_feedback(trace: Trace) -> None:
    cut = select_cut(trace)
    assert (cut is None) == (not trace.has_feedback)
    if cut is not None and cut.turn is not None:
        assert trace.turns[cut.turn].role == "assistant"
