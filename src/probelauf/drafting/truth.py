"""Ground truth by execution: run a draft's reference calls and derive or check its expectations.

The drafter proposes fixtures, ``origin.reference_calls`` and ``expected``. Here the
reference calls run against the freshly seeded environment:

- **State changes** are computed: the diff becomes ``end_state`` predicates. Predicates the
  drafter wrote are kept only if they hold afterwards.
- **No state change** means ``state_unchanged: true``.
- **Facts** are checked, not computed: every expected string must appear in a call result.
  Booleans, and numbers that aren't a value in any result (totals, counts), are left for
  the reviewer.
- **Tool calls in the history** must agree with the fixtures: see
  :func:`check_history_calls`.

Anything inconsistent raises :exc:`GroundTruthError`, whose message goes back to the drafter.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import JsonValue

from probelauf.core.adapters import DraftingEnvironment, Snapshot, ToolCall
from probelauf.core.scenario import Expected, Fact, Row, Scenario, StatePredicate
from probelauf.running.grade import check_end_state, diff_snapshots, values_equal


class GroundTruthError(ValueError):
    """A draft's fixtures, reference calls and expectations don't fit together."""


@dataclass(frozen=True)
class GroundTruth:
    """The outcome of :func:`compute_ground_truth`.

    Attributes:
        scenario (Scenario): The draft with ``end_state`` / ``state_unchanged`` set from
            the execution.
        calls (list[ToolCall]): The reference calls with their actual results.
        diff (list[str]): State changes made by the reference calls, see
            :func:`~probelauf.running.grade.diff_snapshots`.
        checked_facts (list[str]): ``answer_facts`` whose values were found in the results.
        unchecked_facts (list[str]): ``answer_facts`` a person has to confirm.
    """

    scenario: Scenario
    calls: list[ToolCall]
    diff: list[str]
    checked_facts: list[str] = field(default_factory=list[str])
    unchecked_facts: list[str] = field(default_factory=list[str])


def compute_ground_truth(
    env: DraftingEnvironment, scenario: Scenario, *, derive_state: bool = False
) -> GroundTruth:
    """Run the reference calls of a draft and derive its expected state.

    Args:
        env (DraftingEnvironment): Set up; it's reset to the scenario's fixtures here.
        scenario (Scenario): A draft with ``origin.reference_calls``. No calls is valid for
            a scenario where the agent should call nothing, e.g. an out-of-scope request.
        derive_state (bool): Treat the drafted ``state_unchanged`` as a placeholder: the
            state expectation comes only from the execution, and drafted ``end_state``
            predicates are guards that must hold.

    Returns:
        GroundTruth: The completed scenario and the evidence, see :class:`GroundTruth`.

    Raises:
        GroundTruthError: The fixtures can't be seeded, a tool call in the history returns
            something else on the fixtures, a reference call fails unexpectedly or uses a
            forbidden tool, the step budget is too small, the expected state contradicts
            the execution, or an expected fact isn't in any result.
    """
    expected = scenario.expected
    references = scenario.origin.reference_calls if scenario.origin else []
    forbidden = sorted({c.name for c in references} & set(expected.tools_forbidden))
    if forbidden:
        raise GroundTruthError(
            f"reference calls use tool(s) listed in tools_forbidden: {', '.join(forbidden)}"
        )
    if expected.max_steps is not None and expected.max_steps < len(references):
        raise GroundTruthError(
            f"max_steps is {expected.max_steps}, but the reference solution needs "
            f"{len(references)} tool calls"
        )

    try:
        env.reset(scenario)
        before = env.snapshot()
    except Exception as e:
        raise GroundTruthError(f"fixtures can't be seeded: {type(e).__name__}: {e}") from e
    if any(m.tool_calls for m in scenario.user.history):
        problems = check_history_calls(env, scenario)
        if problems:
            raise GroundTruthError(
                "the fixtures contradict what the agent already saw in the history; they "
                "must not change the results of the earlier tool calls: " + "; ".join(problems)
            )
        env.reset(scenario)
    calls: list[ToolCall] = []
    for i, ref in enumerate(references):
        call = env.call_tool(ref.name, dict(ref.args))
        calls.append(call)
        if call.error is not None and not ref.expect_error:
            raise GroundTruthError(
                f"reference call {i} {ref.name}({_fmt(ref.args)}) failed on the fixtures: "
                f"{call.error}. Fix the fixtures or the call, or set expect_error: true if the "
                "failure is the point of the scenario"
            )
        if call.error is None and ref.expect_error:
            raise GroundTruthError(
                f"reference call {i} {ref.name}({_fmt(ref.args)}) has expect_error: true but "
                "succeeded"
            )
    after = env.snapshot()
    diff = diff_snapshots(before, after)

    updated = _expected_state(expected, before, after, diff, derive_state)
    checked, unchecked = _check_facts(expected.answer_facts or {}, calls)
    return GroundTruth(
        scenario=scenario.model_copy(update={"expected": updated}),
        calls=calls,
        diff=diff,
        checked_facts=checked,
        unchecked_facts=unchecked,
    )


def check_history_calls(env: DraftingEnvironment, scenario: Scenario) -> list[str]:
    """Re-run the tool calls in a scenario's history against its fixtures.

    The fixtures hold the world after the history, so a call only has to return what was
    recorded if no writing call follows it: earlier calls saw the state before that write.
    Writing calls are known from :meth:`~probelauf.core.adapters.DraftingEnvironment.describe`
    or, for tools of unknown kind, from a state change; they aren't compared themselves.

    A recorded result matches if the actual one contains it: lists match item by item in
    any order, dicts on the recorded keys (extra keys are fine), and scalars by
    :func:`~probelauf.running.grade.values_equal`. A recorded error matches any error.

    Args:
        env (DraftingEnvironment): Set up; it's reset to the scenario's fixtures here and
            left in whatever state the calls produce.
        scenario (Scenario): The scenario whose ``user.history`` is checked.

    Returns:
        list[str]: One line per mismatch, naming the call as
        ``history[i].tool_calls[j]``. Empty if everything matches or there are no calls.
    """
    located = [
        (f"history[{i}].tool_calls[{j}]", call)
        for i, message in enumerate(scenario.user.history)
        for j, call in enumerate(message.tool_calls)
    ]
    if not located:
        return []
    writes = {t.name for t in env.describe().tools if t.read_only is False}
    last_write = max((n for n, (_, c) in enumerate(located) if c.name in writes), default=-1)

    env.reset(scenario)
    base = env.snapshot()
    problems: list[str] = []
    for where, recorded in located[last_write + 1 :]:
        actual = env.call_tool(recorded.name, dict(recorded.args))
        if diff_snapshots(base, env.snapshot()):
            problems = []  # a write of unknown kind: the calls before it saw an older state
            env.reset(scenario)
            continue
        label = f"{where} {recorded.name}({_fmt(recorded.args)})"
        if recorded.error is not None or actual.error is not None:
            if (recorded.error is None) != (actual.error is None):
                was = f"error {recorded.error!r}" if recorded.error else _clip(recorded.result)
                now = f"error {actual.error!r}" if actual.error else _clip(actual.result)
                problems.append(f"{label} recorded {was}, but now returns {now}")
        elif not _contains(actual.result, recorded.result):
            problems.append(
                f"{label} recorded {_clip(recorded.result)}, but now returns {_clip(actual.result)}"
            )
    return problems


def _contains(actual: JsonValue, recorded: JsonValue) -> bool:
    """Whether ``actual`` contains ``recorded``, as described in :func:`check_history_calls`."""
    if isinstance(recorded, dict):
        return isinstance(actual, dict) and all(
            k in actual and _contains(actual[k], v) for k, v in recorded.items()
        )
    if isinstance(recorded, list):
        if not isinstance(actual, list) or len(actual) != len(recorded):
            return False
        remaining = list(actual)
        for item in recorded:
            match = next((n for n, a in enumerate(remaining) if _contains(a, item)), None)
            if match is None:
                return False
            remaining.pop(match)
        return True
    return values_equal(actual, recorded)


def _clip(value: Any, limit: int = 300) -> str:
    text = _fmt(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _expected_state(
    expected: Expected, before: Snapshot, after: Snapshot, diff: list[str], derive_state: bool
) -> Expected:
    """``expected`` with ``state_unchanged`` / ``end_state`` matching the execution."""
    drafted = expected.end_state or []
    failing = [
        f"end_state[{i}]: {check.detail}"
        for i, p in enumerate(drafted)
        if not (check := check_end_state(p, after, f"end_state[{i}]")).passed
    ]
    if failing:
        raise GroundTruthError(
            "drafted end_state predicates don't hold after the reference calls: "
            + "; ".join(failing)
        )
    if not diff:
        if any(p.equals is not None and _changes(p, before) for p in drafted):
            raise GroundTruthError(
                "end_state expects a change, but the reference calls change nothing"
            )
        return Expected.model_validate(
            {**_dump(expected), "state_unchanged": True, "end_state": None}
        )
    if expected.state_unchanged and not derive_state:
        raise GroundTruthError(
            "state_unchanged is true, but the reference calls change the state: " + "; ".join(diff)
        )
    computed = state_predicates(before, after)
    extra = [p for p in drafted if p not in computed]
    return Expected.model_validate(
        {**_dump(expected), "state_unchanged": False, "end_state": [*computed, *extra]}
    )


def state_predicates(before: Snapshot, after: Snapshot) -> list[StatePredicate]:
    """Describe the changes between two snapshots as ``end_state`` predicates.

    Rows are identified by their ``id`` column if every row of the table has one. Changed
    rows assert the changed columns, added rows all columns, removed rows their absence.
    Tables without ids are compared as multisets of rows. Non-scalar values are left out.

    Args:
        before (Snapshot): State after reset.
        after (Snapshot): State after the reference calls.

    Returns:
        list[StatePredicate]: One predicate per changed, added or removed row.
    """
    predicates: list[StatePredicate] = []
    for table in sorted(set(before) | set(after)):
        old, new = before.get(table, []), after.get(table, [])
        if _has_ids(old) and _has_ids(new):
            old_by_id = {r["id"]: r for r in old}
            new_by_id = {r["id"]: r for r in new}
            for key, row in new_by_id.items():
                if key not in old_by_id:
                    equals = _scalars({c: v for c, v in row.items() if c != "id"})
                    predicates.append(_predicate(table, {"id": key}, equals))
                elif changed := {
                    c: v
                    for c, v in row.items()
                    if c not in old_by_id[key] or not values_equal(old_by_id[key][c], v)
                }:
                    predicates.append(_predicate(table, {"id": key}, _scalars(changed)))
            for key in old_by_id.keys() - new_by_id.keys():
                predicates.append(StatePredicate(table=table, where={"id": key}, absent=True))
            continue
        remaining = list(old)
        for row in new:
            if row in remaining:
                remaining.remove(row)
            else:
                predicates.append(_predicate(table, _scalars(row), {}))
        for row in remaining:
            predicates.append(StatePredicate(table=table, where=_scalars(row), absent=True))
    return predicates


def _check_facts(facts: dict[str, Fact], calls: list[ToolCall]) -> tuple[list[str], list[str]]:
    """Split facts into checked and unchecked; raise if a string isn't in any result."""
    haystack = "\n".join(
        json.dumps(c.result, ensure_ascii=False, default=str) + "\n" + (c.error or "")
        for c in calls
    )
    numbers = [v for c in calls for v in _scalars_in(c.result) if _is_number(v)]
    checked: list[str] = []
    unchecked: list[str] = []
    missing: list[str] = []
    for name, value in facts.items():
        values = value if isinstance(value, list) else [value]
        if isinstance(value, bool) or not values:
            unchecked.append(name)
            continue
        strings = [v for v in values if isinstance(v, str)]
        absent = [v for v in strings if v not in haystack]
        if absent:
            missing.append(f"{name}: {', '.join(map(repr, absent))}")
        elif all(isinstance(v, str) or any(values_equal(v, n) for n in numbers) for v in values):
            checked.append(name)
        else:
            unchecked.append(name)
    if missing:
        raise GroundTruthError(
            "expected answer_facts values don't appear in any reference call result, so the "
            "agent can't know them: " + "; ".join(missing)
        )
    return checked, unchecked


def _scalars_in(value: JsonValue) -> list[JsonValue]:
    """Every scalar in a JSON value, at any depth."""
    if isinstance(value, dict):
        return [s for v in value.values() for s in _scalars_in(v)]
    if isinstance(value, list):
        return [s for v in value for s in _scalars_in(v)]
    return [value]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _changes(predicate: StatePredicate, before: Snapshot) -> bool:
    """Whether an ``equals`` predicate doesn't already hold before the calls."""
    return not check_end_state(predicate, before, "before").passed


def _has_ids(rows: list[Row]) -> bool:
    ids = [r.get("id") for r in rows]
    return all(i is not None for i in ids) and len(set(map(str, ids))) == len(ids)


def _scalars(row: dict[str, Any]) -> dict[str, Any]:
    return {c: v for c, v in row.items() if v is None or isinstance(v, str | int | float | bool)}


def _predicate(table: str, where: dict[str, Any], equals: dict[str, Any]) -> StatePredicate:
    return StatePredicate(table=table, where=where, equals=equals)


def _dump(expected: Expected) -> dict[str, Any]:
    return expected.model_dump(exclude_defaults=True)


def _fmt(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
