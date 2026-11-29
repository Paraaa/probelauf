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

from probelauf import Expected, Scenario, UserSpec, content_hash, dump_scenario, load_scenario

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
