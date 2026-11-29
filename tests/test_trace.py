from pathlib import Path
from typing import Any

import pytest
from fakes import FakeTraceSource

from probelauf import Trace, TraceError, TraceSource, load_traces, parse_trace
from probelauf.project.config import load_project
from probelauf.project.exceptions import ConfigError

TRACE: dict[str, Any] = {
    "id": "t-1",
    "timestamp": "2026-10-14T09:30:00Z",
    "consent": True,
    "turns": [
        {"role": "user", "content": "Did Mark Weber pay everything?"},
        {
            "role": "assistant",
            "content": "INV-1043 is open.",
            "tool_calls": [
                {"name": "find_customers", "args": {"name": "Mark Weber"}, "result": []},
                {"name": "get_invoices", "args": {"customer_id": "C-9"}, "error": "not found"},
            ],
            "feedback": {"rating": "negative", "comment": "wrong customer"},
        },
    ],
}


def _trace(**changes: Any) -> Trace:
    return parse_trace({**TRACE, **changes}, "test")


def test_parse_trace() -> None:
    trace = _trace()
    assert trace.turns[1].tool_calls[1].error == "not found"
    assert trace.turns[1].feedback is not None and trace.turns[1].feedback.rating == "negative"
    assert trace.has_feedback
    assert not _trace(turns=[TRACE["turns"][0], {"role": "assistant", "content": "x"}]).has_feedback


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"timestamp": "2026-10-14T09:30:00"}, "timezone"),
        ({"turns": [TRACE["turns"][1]]}, "starts with a user turn"),
        ({"turns": [TRACE["turns"][0]]}, "at least one assistant turn"),
        (
            {"turns": [{"role": "user", "content": "x", "feedback": {"rating": "positive"}}]},
            "user turns can't have",
        ),
        ({"rating": "positive"}, "rating"),
    ],
)
def test_invalid_trace_names_the_problem(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(TraceError, match=message) as e:
        _trace(**changes)
    assert str(e.value).startswith("test: ")


def test_load_traces_skips_traces_without_consent() -> None:
    source = FakeTraceSource([_trace(), _trace(id="t-2", consent=False), _trace(id="t-3")])
    assert isinstance(source, TraceSource)
    loaded = load_traces(source)
    assert [t.id for t in loaded.traces] == ["t-1", "t-3"]
    assert loaded.skipped_no_consent == 1


def test_load_traces_rejects_duplicates_and_non_traces() -> None:
    with pytest.raises(TraceError, match="'t-1' appears twice"):
        load_traces(FakeTraceSource([_trace(), _trace()]))
    with pytest.raises(TraceError, match="yielded dict at position 0"):
        load_traces(FakeTraceSource([TRACE]))


def test_trace_source_wiring(tmp_path: Path) -> None:
    dot = tmp_path / ".probelauf"
    dot.mkdir()
    adapters = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    (dot / "probelauf.toml").write_text(adapters)
    with pytest.raises(ConfigError, match="no trace source"):
        load_project(tmp_path).make_trace_source()

    (dot / "probelauf.toml").write_text(adapters + 'traces = "fakes:make_trace_source"\n')
    assert isinstance(load_project(tmp_path).make_trace_source(), FakeTraceSource)

    (dot / "probelauf.toml").write_text(adapters + 'traces = "fakes:not_an_agent"\n')
    with pytest.raises(ConfigError, match="does not implement TraceSource"):
        load_project(tmp_path).make_trace_source()
