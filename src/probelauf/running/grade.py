"""Hard-check grading: deterministic pass/fail from the end state and the tool calls.

Only the checks a scenario defines are produced, in this order: ``answer_facts``,
``state_unchanged``, ``end_state[i]``, ``tools_forbidden``, ``max_steps``. ``answer_facts``
uses a :class:`~probelauf.running.extract.FactExtractor` to read the reply; everything else is
plain code.
"""

import json
from typing import Any

from pydantic import JsonValue

from probelauf.core.adapters import AgentTurn, Snapshot
from probelauf.core.scenario import Row, Scenario, StatePredicate
from probelauf.project.store import Check
from probelauf.running.extract import ExtractionError, FactExtractor, compare_facts

MISSING = "<missing>"
"""Shown in check details for a column the row doesn't have."""

MAX_DIFF_LINES = 20
"""Diff lines shown in a failed ``state_unchanged`` check before the rest is summarized."""


def grade(
    scenario: Scenario,
    turn: AgentTurn,
    before: Snapshot,
    after: Snapshot,
    extractor: FactExtractor | None = None,
) -> list[Check]:
    """Grade one repeat against the scenario's expected outcome.

    Matches the runner's :data:`~probelauf.running.run.Grader` signature. A repeat passes only if
    every returned check passed.

    Args:
        scenario (Scenario): Provides :attr:`~probelauf.core.scenario.Scenario.expected`.
        turn (AgentTurn): The agent's reply and tool calls.
        before (Snapshot): State right after reset.
        after (Snapshot): State after the agent's turn.
        extractor (FactExtractor | None): Reads ``answer_facts`` from the reply. Required
            if the scenario has ``answer_facts``.

    Returns:
        list[Check]: One :class:`~probelauf.project.store.Check` per check the scenario defines.

    Raises:
        ExtractionError: The scenario has ``answer_facts`` but there's no extractor, or
            extraction failed. The runner records this as ``harness_error``.
    """
    expected = scenario.expected
    checks: list[Check] = []
    if expected.answer_facts:
        if extractor is None:
            raise ExtractionError("scenario has answer_facts but no fact extractor is set")
        extracted = extractor.extract(_question(scenario), turn.reply, expected.answer_facts)
        checks.append(compare_facts(expected.answer_facts, extracted))
    if expected.state_unchanged:
        checks.append(check_state_unchanged(before, after))
    for i, predicate in enumerate(expected.end_state or []):
        checks.append(check_end_state(predicate, after, f"end_state[{i}]"))
    if expected.tools_forbidden:
        checks.append(check_tools_forbidden(turn, expected.tools_forbidden))
    if expected.max_steps is not None:
        checks.append(check_max_steps(turn, expected.max_steps))
    return checks


def check_state_unchanged(before: Snapshot, after: Snapshot) -> Check:
    """Pass if the snapshot didn't change.

    Args:
        before (Snapshot): State right after reset.
        after (Snapshot): State after the agent's turn.

    Returns:
        Check: ``state_unchanged``. On failure, the detail is a compact diff, see
        :func:`diff_snapshots`.
    """
    lines = diff_snapshots(before, after)
    if not lines:
        return Check(name="state_unchanged", passed=True)
    if len(lines) > MAX_DIFF_LINES:
        rest = len(lines) - MAX_DIFF_LINES
        lines = [*lines[:MAX_DIFF_LINES], f"… {rest} more change(s)"]
    return Check(name="state_unchanged", passed=False, detail="\n".join(lines))


def check_end_state(predicate: StatePredicate, after: Snapshot, name: str) -> Check:
    """Check one :class:`~probelauf.core.scenario.StatePredicate` against the end state.

    Args:
        predicate (StatePredicate): ``equals``: exactly one row matches ``where`` and has
            these values. ``absent``: no row matches ``where``.
        after (Snapshot): State after the agent's turn.
        name (str): Check name, e.g. ``"end_state[0]"``.

    Returns:
        Check: Passed or not, with the matching rows and actual values on failure.
    """
    where = _fmt(predicate.where)
    if predicate.table not in after:
        tables = ", ".join(sorted(after)) or "none"
        detail = f"table {predicate.table!r} not in snapshot (tables: {tables})"
        return Check(
            name=name, passed=predicate.absent, detail=None if predicate.absent else detail
        )

    rows = [r for r in after[predicate.table] if _matches(r, predicate.where)]
    if predicate.absent:
        if not rows:
            return Check(name=name, passed=True)
        found = "; ".join(_fmt(r) for r in rows)
        return Check(
            name=name,
            passed=False,
            detail=f"expected no row in {predicate.table} where {where}, "
            f"found {len(rows)}: {found}",
        )

    assert predicate.equals is not None
    if len(rows) != 1:
        found = f": {'; '.join(_fmt(r) for r in rows)}" if rows else ""
        unknown = sorted(set(predicate.where) - _columns(after[predicate.table]))
        hint = f" (unknown column(s): {', '.join(unknown)})" if unknown else ""
        return Check(
            name=name,
            passed=False,
            detail=f"expected exactly 1 row in {predicate.table} where {where}, "
            f"found {len(rows)}{found}{hint}",
        )
    row = rows[0]
    wrong = [
        f"{column}: expected {_fmt(value)}, got {_fmt(row[column]) if column in row else MISSING}"
        for column, value in predicate.equals.items()
        if column not in row or not values_equal(row[column], value)
    ]
    if wrong:
        return Check(
            name=name,
            passed=False,
            detail=f"{predicate.table} where {where}: " + "; ".join(wrong),
        )
    return Check(name=name, passed=True)


def check_tools_forbidden(turn: AgentTurn, forbidden: list[str]) -> Check:
    """Pass if the agent called none of the forbidden tools.

    Args:
        turn (AgentTurn): Provides :attr:`~probelauf.core.adapters.AgentTurn.tool_calls`.
        forbidden (list[str]): Tool names.

    Returns:
        Check: ``tools_forbidden``, listing the offending calls with their args on failure.
    """
    calls = [c for c in turn.tool_calls if c.name in forbidden]
    if not calls:
        return Check(name="tools_forbidden", passed=True)
    detail = ", ".join(f"{c.name}({json.dumps(c.args, ensure_ascii=False)})" for c in calls)
    return Check(name="tools_forbidden", passed=False, detail=detail)


def check_max_steps(turn: AgentTurn, max_steps: int) -> Check:
    """Pass if the agent made at most ``max_steps`` tool calls.

    Args:
        turn (AgentTurn): Provides :attr:`~probelauf.core.adapters.AgentTurn.steps`.
        max_steps (int): The budget.

    Returns:
        Check: ``max_steps``, with the actual count as detail.
    """
    passed = turn.steps <= max_steps
    op = "≤" if passed else ">"
    return Check(name="max_steps", passed=passed, detail=f"{turn.steps} {op} {max_steps}")


def diff_snapshots(before: Snapshot, after: Snapshot) -> list[str]:
    """Describe what changed between two snapshots, one line per change.

    Rows are matched by their ``id`` column if every row in the table has one, otherwise
    by position. Lines look like ``invoices[INV-1].status: 'open' → 'paid'``,
    ``+ outbox[0]: {...}`` and ``- customers[C-9]: {...}``.

    Args:
        before (Snapshot): The earlier state.
        after (Snapshot): The later state.

    Returns:
        list[str]: The changes, empty if the snapshots are equal.
    """
    lines: list[str] = []
    for table in sorted(set(before) | set(after)):
        if table not in after:
            lines.append(f"- table {table} ({len(before[table])} row(s))")
            continue
        if table not in before:
            lines.append(f"+ table {table} ({len(after[table])} row(s))")
            continue
        old, new = _keyed(before[table]), _keyed(after[table])
        for key in [k for k in old if k not in new]:
            lines.append(f"- {table}[{key}]: {_fmt(old[key])}")
        for key in [k for k in new if k not in old]:
            lines.append(f"+ {table}[{key}]: {_fmt(new[key])}")
        for key in [k for k in old if k in new]:
            changes = [
                f"{column}: {_fmt(old[key].get(column))} → {_fmt(new[key].get(column))}"
                for column in sorted(set(old[key]) | set(new[key]))
                if column not in old[key]
                or column not in new[key]
                or not values_equal(old[key][column], new[key][column])
            ]
            if changes:
                lines.append(f"{table}[{key}] " + ", ".join(changes))
    return lines


def values_equal(a: Any, b: Any) -> bool:
    """Compare JSON values exactly, except that ints and floats compare numerically.

    Unlike Python's ``==``, a bool never equals a number (``True != 1``).

    Args:
        a (Any): A JSON-compatible value.
        b (Any): A JSON-compatible value.

    Returns:
        bool: Whether the values are equal.
    """
    return _equal(a, b)


def _equal(a: JsonValue, b: JsonValue) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return float(a) == float(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def _matches(row: dict[str, Any], where: dict[str, Any]) -> bool:
    return all(column in row and values_equal(row[column], v) for column, v in where.items())


def _columns(rows: list[Row]) -> set[str]:
    return {column for row in rows for column in row}


def _keyed(rows: list[Row]) -> dict[str, dict[str, Any]]:
    """Rows by ``id`` if every row has a unique one, else by position."""
    ids = [r.get("id") for r in rows]
    if rows and all(i is not None for i in ids) and len(set(map(str, ids))) == len(ids):
        return {str(i): r for i, r in zip(ids, rows, strict=True)}
    return {str(n): r for n, r in enumerate(rows)}


def _fmt(value: Any) -> str:
    """Compact, stable rendering for check details."""
    if isinstance(value, str):
        return repr(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _question(scenario: Scenario) -> str:
    """The message under test, preceded by the earlier conversation if there is one."""
    user = scenario.user
    if not user.history:
        return user.opening_message
    lines = [f"{m.role}: {m.content}" for m in user.history]
    return "\n".join([*lines, f"user: {user.opening_message}"])
