"""Property tests for the core: YAML round trip, content hash, dates in fixtures."""

import json
import random
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hypothesis import example, given
from hypothesis import strategies as st
from strategies import iso_dates, names, scenarios

from probelauf import (
    Expected,
    Origin,
    Scenario,
    UserSpec,
    content_hash,
    dump_scenario,
    in_split,
    load_scenario,
    split_of,
)

WITH_LINE_BREAKS = Scenario(
    id="line-breaks",
    version=1,
    clock=datetime(2026, 1, 1, tzinfo=UTC),
    user=UserSpec(opening_message="a\x85b", goal="\u2028"),
    fixtures={"t": [{"c": "x\x85"}]},
    expected=Expected(answer_facts={"a": "\x85"}),
)
"""Characters YAML reads as line breaks, which PyYAML mangles unless they're escaped."""


def _reload(text: str) -> Scenario:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "s.yaml"
        path.write_text(text, encoding="utf-8")
        return load_scenario(path)


def _shuffled(value: Any, rng: random.Random) -> Any:
    """``value`` with every mapping's keys in a random order; lists keep their order."""
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _shuffled(v, rng) for k, v in items}
    if isinstance(value, list):
        return [_shuffled(v, rng) for v in value]
    return value


@given(scenarios)
@example(WITH_LINE_BREAKS)
def test_reading_a_written_scenario_gives_the_same_scenario(scenario: Scenario) -> None:
    reloaded = _reload(dump_scenario(scenario))
    assert reloaded == scenario
    assert content_hash(reloaded) == content_hash(scenario)


@given(scenarios, st.randoms())
def test_the_content_hash_ignores_key_order(scenario: Scenario, rng: random.Random) -> None:
    data = _shuffled(scenario.model_dump(mode="json", exclude_defaults=True), rng)
    assert content_hash(Scenario.model_validate(data)) == content_hash(scenario)


@given(scenarios)
def test_the_content_hash_ignores_explicit_defaults(scenario: Scenario) -> None:
    explicit = Scenario.model_validate(scenario.model_dump(mode="json"))
    assert content_hash(explicit) == content_hash(scenario)


@given(scenarios, st.integers(1, 1000))
def test_the_content_hash_changes_with_the_content(scenario: Scenario, version: int) -> None:
    changed = scenario.model_copy(update={"version": version})
    assert (content_hash(changed) == content_hash(scenario)) == (version == scenario.version)


@given(scenarios, names, names, iso_dates)
def test_dates_in_fixtures_stay_strings(
    scenario: Scenario, table: str, column: str, date: str
) -> None:
    fixtures = {**scenario.fixtures, table: [{column: date}]}
    text = dump_scenario(scenario.model_copy(update={"fixtures": fixtures}))
    # also as a plain, unquoted YAML scalar, the way a person would write it
    text = text.replace(json.dumps(date), date).replace(f"'{date}'", date)
    value = _reload(text).fixtures[table][0][column]
    assert isinstance(value, str) and value == date


# --- training and test set ---------------------------------------------------------------

shares = st.floats(min_value=0.01, max_value=0.99)


@given(scenarios, shares, shares)
def test_a_larger_test_share_only_moves_scenarios_into_the_test_set(
    scenario: Scenario, a: float, b: float
) -> None:
    low, high = sorted((a, b))
    if split_of(scenario, low) == "test":
        assert split_of(scenario, high) == "test"


@given(st.lists(scenarios, max_size=8, unique_by=lambda s: s.id), shares)
def test_the_two_sets_partition_the_scenarios_in_order(
    scenarios_: list[Scenario], share: float
) -> None:
    train, test = in_split(scenarios_, "train", share), in_split(scenarios_, "test", share)

    assert sorted(s.id for s in train + test) == sorted(s.id for s in scenarios_)
    assert not {s.id for s in train} & {s.id for s in test}
    assert train == [s for s in scenarios_ if s in train]


@given(scenarios, scenarios, st.text(min_size=1, max_size=10), shares)
def test_scenarios_from_the_same_trace_share_a_set(
    a: Scenario, b: Scenario, trace: str, share: float
) -> None:
    a = a.model_copy(update={"origin": Origin(source_traces=[trace])})
    b = b.model_copy(update={"origin": Origin(source_traces=[trace, "other"])})

    assert split_of(a, share) == split_of(b, share)


@given(scenarios, shares)
def test_the_set_depends_on_the_id_not_the_content(scenario: Scenario, share: float) -> None:
    changed = scenario.model_copy(update={"version": scenario.version + 1, "fixtures": {}})

    assert split_of(changed, share) == split_of(scenario, share)
