"""The scaffold: everything about a draft scenario that follows mechanically from the trace.

Given a trace, the turn under test and the environment description, the scaffold holds the
clock, the conversation history, the message under test and the fixtures, without any LLM.
What's left for the drafter is judgment: the correct tool calls, the expected answer and
the records the trace doesn't show.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import JsonValue

from probelauf.core.adapters import EnvironmentDescription, FixtureBuilder
from probelauf.core.scenario import Fixtures, HistoryMessage, Row
from probelauf.core.toolcall import ToolCall
from probelauf.drafting.constants import MIN_MATCHING_FIELDS, MIN_MATCHING_SHARE
from probelauf.drafting.exceptions import ScaffoldError
from probelauf.drafting.trace import Trace, TraceTurn


@dataclass(frozen=True)
class Scaffold:
    """The mechanical part of a draft scenario.

    Attributes:
        trace_id (str): The source trace.
        cut_turn (int): Index of the assistant turn under test.
        clock (str): The trace's start time, ISO 8601 with ``Z``.
        history (list[HistoryMessage]): The turns before the message under test, with the
            agent's tool calls; consecutive messages of one role merged.
        opening_message (str): The user message(s) right before the turn under test.
        fixtures (Fixtures): Rows found in the tool results up to
            the cut, by table; the last version of a row wins.
        tested_calls (list[ToolCall]): The tool calls of the turn under test, as
            recorded.
    """

    trace_id: str
    cut_turn: int
    clock: str
    history: list[HistoryMessage]
    opening_message: str
    fixtures: Fixtures
    tested_calls: list[ToolCall]


def build_scaffold(
    trace: Trace,
    cut_turn: int,
    description: EnvironmentDescription,
    fixture_builder: FixtureBuilder | None = None,
) -> Scaffold:
    """Build the scaffold for one turn of a trace.

    Fixtures come from the results of every tool call before the turn under test, plus the
    read-only calls of that turn up to its first writing call (later results already show
    the state after the agent acted). The environment's
    :meth:`~probelauf.core.adapters.FixtureBuilder.fixtures_from_calls` turns them into rows
    if it has one; otherwise, or if it returns ``None``, :func:`guess_fixtures` does.

    Args:
        trace (Trace): The source trace.
        cut_turn (int): Index of the assistant turn under test.
        description (EnvironmentDescription): Tables, columns and which tools are read-only.
        fixture_builder (FixtureBuilder | None): The environment, if it builds fixtures
            from tool calls itself.

    Returns:
        Scaffold: See :class:`Scaffold`.

    Raises:
        ScaffoldError: ``cut_turn`` isn't an assistant turn, no user message precedes it,
            or ``fixture_builder`` raised or returned an unknown table or column.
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

    history = _merge(turns[:start])
    if history and history[-1].role == "user":
        asked = [history.pop().content, *asked]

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
        history=history,
        opening_message="\n\n".join(asked),
        fixtures=_fixtures(trace.id, calls, description.tables, fixture_builder),
        tested_calls=list(turns[cut_turn].tool_calls),
    )


def guess_fixtures(calls: list[ToolCall], tables: dict[str, list[str]]) -> Fixtures:
    """Guess fixture rows from recorded tool results.

    A result object becomes a row of the table whose columns cover its fields best; fields
    that aren't columns are dropped. Objects are the result itself, its list items, and
    dicts in lists inside it. Rows are keyed by ``id`` if they have one. This works for
    tools that return plain table rows; for nested views, the environment can implement
    :class:`~probelauf.core.adapters.FixtureBuilder` and call this for the other tools.

    Args:
        calls (list[ToolCall]): Calls in order; failed calls are ignored.
        tables (dict[str, list[str]]): Table name to columns.

    Returns:
        Fixtures: Table to rows, in first-seen order, each row in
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


def _fixtures(
    trace_id: str,
    calls: list[ToolCall],
    tables: dict[str, list[str]],
    builder: FixtureBuilder | None,
) -> Fixtures:
    """The builder's fixtures, checked against ``tables``, or the guessed ones."""
    if builder is None:
        return guess_fixtures(calls, tables)
    try:
        built = builder.fixtures_from_calls(calls)
    except Exception as e:
        raise ScaffoldError(
            f"fixtures_from_calls raised for trace {trace_id}: {type(e).__name__}: {e}"
        ) from e
    if built is None:
        return guess_fixtures(calls, tables)
    problems = unknown_columns(built, tables)
    if problems:
        raise ScaffoldError(
            f"fixtures_from_calls returned invalid fixtures for trace {trace_id}: "
            + "; ".join(problems)
        )
    return {table: rows for table, rows in built.items() if rows}


def unknown_columns(fixtures: Fixtures, tables: dict[str, list[str]]) -> list[str]:
    """List the unknown tables and columns in ``fixtures``.

    Args:
        fixtures (Fixtures): Table name to rows.
        tables (dict[str, list[str]]): Table name to columns, from the environment.

    Returns:
        list[str]: One message per unknown table, or per table with unknown columns.
    """
    problems: list[str] = []
    for table, rows in fixtures.items():
        if table not in tables:
            problems.append(f"unknown table {table!r} (tables: {', '.join(tables)})")
            continue
        unknown = sorted({c for r in rows for c in r} - set(tables[table]))
        if unknown:
            problems.append(
                f"unknown column(s) in {table}: {', '.join(unknown)} "
                f"(columns: {', '.join(tables[table])})"
            )
    return problems


def _objects(result: JsonValue) -> list[Row]:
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


def _merge(turns: list[TraceTurn]) -> list[HistoryMessage]:
    """Merge consecutive turns of one role, dropping empty ones.

    The tool calls of an empty assistant turn go to the next assistant text of the same
    run; without one, they are dropped with the turn.
    """
    merged: list[HistoryMessage] = []
    pending: list[ToolCall] = []
    for turn in turns:
        calls = list(turn.tool_calls)
        if not turn.content.strip():
            pending = [*pending, *calls] if turn.role == "assistant" else []
            continue
        if turn.role == "user":
            pending = []
        calls = [*pending, *calls]
        pending = []
        if merged and merged[-1].role == turn.role:
            last = merged[-1]
            merged[-1] = last.model_copy(
                update={
                    "content": last.content + "\n\n" + turn.content,
                    "tool_calls": [*last.tool_calls, *calls],
                }
            )
        else:
            merged.append(HistoryMessage(role=turn.role, content=turn.content, tool_calls=calls))
    return merged
