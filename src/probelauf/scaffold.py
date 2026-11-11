"""The scaffold: everything about a draft scenario that follows mechanically from the trace.

Given a trace, the turn under test and the environment description, the scaffold holds the
clock, the conversation history, the message under test and the fixtures, without any LLM.
What's left for the drafter is judgment: the correct tool calls, the expected answer and
the records the trace doesn't show.
"""

from dataclasses import dataclass
from typing import Any

from probelauf.adapters import EnvironmentDescription
from probelauf.scenario import HistoryMessage
from probelauf.trace import Trace, TraceToolCall

MIN_MATCHING_FIELDS = 2
"""A result object needs at least this many fields that are columns of a table."""

MIN_MATCHING_SHARE = 0.8
"""Share of a result object's fields that must be columns of the table it's mapped to."""


class ScaffoldError(ValueError):
    """The turn under test isn't an assistant turn preceded by a user message."""


@dataclass(frozen=True)
class Scaffold:
    """The mechanical part of a draft scenario.

    Attributes:
        trace_id (str): The source trace.
        cut_turn (int): Index of the assistant turn under test.
        clock (str): The trace's start time, ISO 8601 with ``Z``.
        history (list[HistoryMessage]): Text of the turns before the message under test,
            consecutive messages of one role merged.
        opening_message (str): The user message(s) right before the turn under test.
        fixtures (dict[str, list[dict[str, Any]]]): Rows found in the tool results up to
            the cut, by table; the last version of a row wins.
        tested_calls (list[TraceToolCall]): The tool calls of the turn under test, as
            recorded.
    """

    trace_id: str
    cut_turn: int
    clock: str
    history: list[HistoryMessage]
    opening_message: str
    fixtures: dict[str, list[dict[str, Any]]]
    tested_calls: list[TraceToolCall]


def build_scaffold(trace: Trace, cut_turn: int, description: EnvironmentDescription) -> Scaffold:
    """Build the scaffold for one turn of a trace.

    Fixtures come from the results of every tool call before the turn under test, plus the
    read-only calls of that turn up to its first writing call (later results already show
    the state after the agent acted). A result object becomes a row of the table whose
    columns cover its fields best; fields that aren't columns are dropped. Rows are keyed by
    ``id`` if they have one.

    Args:
        trace (Trace): The source trace.
        cut_turn (int): Index of the assistant turn under test.
        description (EnvironmentDescription): Tables, columns and which tools are read-only.

    Returns:
        Scaffold: See :class:`Scaffold`.

    Raises:
        ScaffoldError: ``cut_turn`` isn't an assistant turn, or no user message precedes it.
    """
    turns = trace.turns
    if not 0 <= cut_turn < len(turns) or turns[cut_turn].role != "assistant":
        raise ScaffoldError(f"turn {cut_turn} of trace {trace.id} isn't an assistant turn")
    start = cut_turn
    while start > 0 and turns[start - 1].role == "user":
        start -= 1
    asked = [t.content for t in turns[start:cut_turn] if t.content.strip()]
    if not asked:
        raise ScaffoldError(f"no user message before turn {cut_turn} of trace {trace.id}")

    history = _merge([(t.role, t.content) for t in turns[:start]])
    if history and history[-1][0] == "user":
        asked = [history.pop()[1], *asked]

    writes = {t.name for t in description.tools if t.read_only is False}
    calls = [c for t in turns[:cut_turn] if t.role == "assistant" for c in t.tool_calls]
    for call in turns[cut_turn].tool_calls:
        if call.name in writes:
            break
        calls.append(call)

    return Scaffold(
        trace_id=trace.id,
        cut_turn=cut_turn,
        clock=trace.timestamp.isoformat().replace("+00:00", "Z"),
        history=[HistoryMessage(role=r, content=c) for r, c in history],  # type: ignore[arg-type]
        opening_message="\n\n".join(asked),
        fixtures=fixtures_from_calls(calls, description.tables),
        tested_calls=list(turns[cut_turn].tool_calls),
    )


def fixtures_from_calls(
    calls: list[TraceToolCall], tables: dict[str, list[str]]
) -> dict[str, list[dict[str, Any]]]:
    """Collect fixture rows from recorded tool results.

    Args:
        calls (list[TraceToolCall]): Calls in order; failed calls are ignored.
        tables (dict[str, list[str]]): Table name to columns.

    Returns:
        dict[str, list[dict[str, Any]]]: Table to rows, in first-seen order, each row in
        its last-seen version. Tables without rows are left out.
    """
    rows: dict[str, dict[Any, dict[str, Any]]] = {}
    for call in calls:
        if call.error is not None:
            continue
        for obj in _objects(call.result):
            table = _table_for(obj, tables)
            if table is None:
                continue
            row = {k: v for k, v in obj.items() if k in tables[table]}
            key = row.get("id", repr(sorted(row.items(), key=lambda kv: kv[0])))
            rows.setdefault(table, {})[key] = row  # keeps first position, takes last version
    return {table: list(by_key.values()) for table, by_key in rows.items() if by_key}


def _objects(result: Any) -> list[dict[str, Any]]:
    """Dicts in a result: the result itself, its list items, or lists of dicts inside it."""
    if isinstance(result, list):
        return [r for r in result if isinstance(r, dict)]
    if not isinstance(result, dict):
        return []
    nested = [
        item
        for value in result.values()
        if isinstance(value, list)
        for item in value
        if isinstance(item, dict)
    ]
    return [result, *nested]


def _table_for(obj: dict[str, Any], tables: dict[str, list[str]]) -> str | None:
    """The table whose columns cover the object's fields best, if good enough."""
    best: tuple[int, int] | None = None
    best_table: str | None = None
    for table, columns in tables.items():
        matching = len(set(obj) & set(columns))
        share = matching / len(obj) if obj else 0.0
        if matching >= MIN_MATCHING_FIELDS and share >= MIN_MATCHING_SHARE:
            score = (matching, -len(columns))  # most matching fields, then the narrowest table
            if best is None or score > best:
                best, best_table = score, table
    return best_table


def _merge(messages: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drop empty messages and merge consecutive messages of the same role."""
    merged: list[tuple[str, str]] = []
    for role, content in messages:
        if not content.strip():
            continue
        if merged and merged[-1][0] == role:
            merged[-1] = (role, merged[-1][1] + "\n\n" + content)
        else:
            merged.append((role, content))
    return merged
