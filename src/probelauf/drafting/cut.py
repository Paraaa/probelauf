"""Cut selection: which assistant turn of a trace becomes the turn under test.

The turns before the cut become the scenario's history. Only the first mistake is cut,
because the history of any later turn already contains the old agent's error.
"""

from dataclasses import dataclass

from probelauf.drafting.trace import Rating, Trace


@dataclass(frozen=True)
class Cut:
    """Where to cut a trace.

    Attributes:
        turn (int | None): Index in :attr:`~probelauf.drafting.trace.Trace.turns` of the assistant
            turn under test. ``None`` when the drafter has to find the first faulty turn
            itself: the trace is rated negative as a whole and has several assistant turns.
        rating (Rating): The feedback the cut is based on.
        reason (str): Why this turn, for the review.
    """

    turn: int | None
    rating: Rating
    reason: str


def select_cut(trace: Trace) -> Cut | None:
    """Choose the turn under test from the trace's feedback.

    Rules, in order:

    1. Feedback per turn: the first negatively rated assistant turn; if all rated turns are
       positive, the last positively rated one.
    2. Feedback on the trace only: positive → the last assistant turn; negative → the only
       assistant turn, or ``turn=None`` (the drafter picks) if there are several.
    3. No feedback: no cut.

    Args:
        trace (Trace): The trace to cut.

    Returns:
        Cut | None: The :class:`Cut`, or ``None`` if the trace has no feedback.
    """
    assistant = [i for i, t in enumerate(trace.turns) if t.role == "assistant"]
    rated = [(i, f) for i in assistant if (f := trace.turns[i].feedback) is not None]
    negative = [i for i, f in rated if f.rating == "negative"]
    if negative:
        return Cut(negative[0], "negative", "first negatively rated assistant turn")
    if rated:
        return Cut(rated[-1][0], "positive", "last positively rated assistant turn")
    if trace.feedback is None:
        return None
    if trace.feedback.rating == "positive":
        return Cut(assistant[-1], "positive", "trace rated positive: last assistant turn")
    if len(assistant) == 1:
        return Cut(assistant[0], "negative", "trace rated negative: its only assistant turn")
    return Cut(None, "negative", "trace rated negative: the drafter picks the first faulty turn")
