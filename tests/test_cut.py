from typing import Any

import pytest

from probelauf import Trace, parse_trace
from probelauf.drafting.cut import Cut, select_cut


def _trace(ratings: list[str | None], trace_rating: str | None = None) -> Trace:
    turns: list[dict[str, Any]] = []
    for rating in ratings:
        turns.append({"role": "user", "content": "question"})
        turn: dict[str, Any] = {"role": "assistant", "content": "answer"}
        if rating:
            turn["feedback"] = {"rating": rating}
        turns.append(turn)
    data: dict[str, Any] = {
        "id": "t",
        "timestamp": "2026-10-14T09:30:00Z",
        "consent": True,
        "turns": turns,
    }
    if trace_rating:
        data["feedback"] = {"rating": trace_rating}
    return parse_trace(data, "test")


@pytest.mark.parametrize(
    ("ratings", "trace_rating", "turn", "rating"),
    [
        (["positive", "negative", "negative"], None, 3, "negative"),
        (["positive", None, "positive", None], None, 5, "positive"),
        ([None, "negative"], "positive", 3, "negative"),
        ([None, None], "positive", 3, "positive"),
        ([None], "negative", 1, "negative"),
        ([None, None], "negative", None, "negative"),
    ],
)
def test_select_cut(
    ratings: list[str | None], trace_rating: str | None, turn: int | None, rating: str
) -> None:
    cut = select_cut(_trace(ratings, trace_rating))
    assert isinstance(cut, Cut) and (cut.turn, cut.rating) == (turn, rating)
    assert cut.reason


def test_no_feedback_no_cut() -> None:
    assert select_cut(_trace([None, None])) is None
