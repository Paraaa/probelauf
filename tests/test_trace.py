import json
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeTraceSource

from probelauf import (
    JsonTraceSource,
    Trace,
    TraceError,
    TraceSource,
    load_traces,
    parse_trace,
)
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
    with pytest.raises(ConfigError, match=r"no trace source: set `traces_dir"):
        load_project(tmp_path).make_trace_source()

    (dot / "probelauf.toml").write_text(adapters + 'traces = "fakes:make_trace_source"\n')
    assert isinstance(load_project(tmp_path).make_trace_source(), FakeTraceSource)

    (dot / "probelauf.toml").write_text(adapters + 'traces = "fakes:not_an_agent"\n')
    with pytest.raises(ConfigError, match="does not implement TraceSource"):
        load_project(tmp_path).make_trace_source()


# --- built-in format: [draft] traces_dir ------------------------------------------------

ADAPTERS = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'


def _write_project(tmp_path: Path, toml: str) -> Path:
    dot = tmp_path / ".probelauf"
    dot.mkdir()
    (dot / "probelauf.toml").write_text(toml)
    return dot


def test_json_trace_source_reads_one_trace_per_file_in_name_order(tmp_path: Path) -> None:
    (tmp_path / "b.json").write_text(json.dumps({**TRACE, "id": "t-b"}))
    (tmp_path / "a.json").write_text(json.dumps({**TRACE, "id": "t-a", "consent": False}))
    (tmp_path / "notes.txt").write_text("not a trace")

    loaded = load_traces(JsonTraceSource(tmp_path))

    assert [t.id for t in loaded.traces] == ["t-b"]
    assert loaded.skipped_no_consent == 1


def test_json_trace_source_names_the_broken_file(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("{")
    with pytest.raises(TraceError, match=r"bad\.json: invalid JSON"):
        list(JsonTraceSource(tmp_path).traces())

    (tmp_path / "bad.json").write_text(json.dumps({**TRACE, "turns": []}))
    with pytest.raises(TraceError, match=r"(?s)bad\.json: .*turns"):
        list(JsonTraceSource(tmp_path).traces())

    with pytest.raises(TraceError, match="is not a directory"):
        list(JsonTraceSource(tmp_path / "missing").traces())


def test_traces_dir_wires_the_built_in_source(tmp_path: Path) -> None:
    _write_project(tmp_path, ADAPTERS + '[draft]\ntraces_dir = "traces"\n')

    source = load_project(tmp_path).make_trace_source()

    assert isinstance(source, JsonTraceSource)
    assert source.directory == (tmp_path / ".probelauf" / "traces").resolve()


def test_traces_dir_and_a_trace_source_factory_exclude_each_other(tmp_path: Path) -> None:
    toml = ADAPTERS + 'traces = "fakes:make_trace_source"\n[draft]\ntraces_dir = "traces"\n'
    _write_project(tmp_path, toml)
    with pytest.raises(ConfigError, match=r"either \[adapters\] traces or \[draft\] traces_dir"):
        load_project(tmp_path)


def test_the_published_trace_schema_matches_the_model() -> None:
    published = Path(__file__).parent.parent / "docs" / "public" / "schema" / "trace.json"
    assert json.loads(published.read_text()) == Trace.model_json_schema(), (
        "regenerate docs/public/schema/trace.json"
    )
