"""Property tests for grading: the snapshot diff and the fact comparison."""

import random

from hypothesis import assume, given
from hypothesis import strategies as st
from pydantic import JsonValue
from strategies import facts, names, numbers, rows, scalars, snapshots

from probelauf import Snapshot, diff_snapshots
from probelauf.core.scenario import Fact
from probelauf.core.values import values_equal
from probelauf.running.constants import ABS_TOLERANCE
from probelauf.running.extract import compare_facts


@given(snapshots)
def test_a_snapshot_has_no_diff_with_itself(snapshot: Snapshot) -> None:
    assert diff_snapshots(snapshot, snapshot) == []


@given(snapshots, snapshots)
def test_the_diff_is_empty_in_both_directions_or_neither(a: Snapshot, b: Snapshot) -> None:
    assert (diff_snapshots(a, b) == []) == (diff_snapshots(b, a) == [])


@given(snapshots, st.data())
def test_changing_a_value_shows_in_the_diff(snapshot: Snapshot, data: st.DataObject) -> None:
    cells = [(t, i, c) for t, rs in snapshot.items() for i, r in enumerate(rs) for c in r]
    assume(cells)
    table, index, column = data.draw(st.sampled_from(cells))
    value = data.draw(scalars.filter(lambda v: not values_equal(v, snapshot[table][index][column])))
    assume(column != "id")  # a new id is a removed and an added row, covered below
    changed = {t: [dict(r) for r in rs] for t, rs in snapshot.items()}
    changed[table][index][column] = value
    assert diff_snapshots(snapshot, changed) != []


@given(snapshots, names, rows)
def test_adding_a_row_or_table_shows_in_the_diff(snapshot: Snapshot, table: str, row: dict) -> None:
    added = {**snapshot, table: [*snapshot.get(table, []), row]}
    assert diff_snapshots(snapshot, added) != []
    assert diff_snapshots(added, snapshot) != []


@given(snapshots)
def test_removing_a_table_shows_in_the_diff(snapshot: Snapshot) -> None:
    assume(snapshot)
    table = sorted(snapshot)[0]
    removed = {t: rs for t, rs in snapshot.items() if t != table}
    assert diff_snapshots(snapshot, removed) != []


@given(st.dictionaries(names, facts, min_size=1, max_size=4))
def test_facts_always_match_themselves(expected: dict[str, Fact]) -> None:
    assert compare_facts(expected, dict(expected)).passed


@given(st.dictionaries(names, facts, min_size=1, max_size=4), st.randoms())
def test_list_order_and_case_do_not_matter(expected: dict[str, Fact], rng: random.Random) -> None:
    def vary(value: Fact) -> JsonValue:
        if isinstance(value, str):
            return f"  {value.upper()} "
        if isinstance(value, list):
            items: list[JsonValue] = [f" {v.upper()}" if isinstance(v, str) else v for v in value]
            rng.shuffle(items)
            return items
        return value

    assert compare_facts(expected, {k: vary(v) for k, v in expected.items()}).passed


@given(numbers, st.floats(-ABS_TOLERANCE * 0.9, ABS_TOLERANCE * 0.9))
def test_numbers_match_within_the_tolerance(value: float, delta: float) -> None:
    assert compare_facts({"total": value}, {"total": value + delta}).passed


@given(numbers, st.floats(1.5, 1e6), st.booleans())
def test_numbers_outside_the_tolerance_never_match(value: float, factor: float, up: bool) -> None:
    gap = max(ABS_TOLERANCE, 1e-6 * abs(value)) * factor
    got = value + gap if up else value - gap
    assert not compare_facts({"total": value}, {"total": got}).passed


@given(st.dictionaries(names, facts, min_size=1, max_size=4), st.data())
def test_a_missing_fact_never_matches(expected: dict[str, Fact], data: st.DataObject) -> None:
    missing = data.draw(st.sampled_from(sorted(expected)))
    extracted: dict[str, Fact | None] = {k: v for k, v in expected.items() if k != missing}
    if data.draw(st.booleans()):
        extracted[missing] = None
    assert not compare_facts(expected, extracted).passed
