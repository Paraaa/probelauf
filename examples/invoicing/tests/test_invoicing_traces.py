import json
from pathlib import Path

import pytest

from invoicing_example.traces import ChatLogSource
from probelauf import TraceError, TraceSource, load_traces
from probelauf.config import load_project

EXAMPLE_DIR = Path(__file__).resolve().parents[1]


def test_project_loads_the_chat_logs_as_traces() -> None:
    source = load_project(EXAMPLE_DIR).make_trace_source()
    assert isinstance(source, TraceSource)

    loaded = load_traces(source)

    assert len(loaded.traces) == 11 and loaded.skipped_no_consent == 0
    by_id = {t.id: t for t in loaded.traces}
    first = by_id["c-001"]
    assert [t.role for t in first.turns] == ["user", "assistant"]
    assert first.turns[1].feedback is not None and first.turns[1].feedback.rating == "negative"
    assert [c.name for c in first.turns[1].tool_calls] == ["find_customers", "get_invoices"]
    assert by_id["c-008"].turns[1].tool_calls[0].error == "customer C-1999 not found"
    assert by_id["c-010"].feedback is not None and by_id["c-010"].turns[1].feedback is None
    assert "c-011" not in by_id


def test_invalid_chat_log_names_the_file(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text(json.dumps({"conversation": "x"}))
    with pytest.raises(TraceError, match=r"bad\.json: not a chat log"):
        list(ChatLogSource(tmp_path).traces())
