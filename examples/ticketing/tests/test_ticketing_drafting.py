"""The adapter's ``fixtures_from_calls`` on the helpdesk traces, against the real server."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from probelauf import (
    DraftingEnvironment,
    FixtureBuilder,
    Scenario,
    Trace,
    build_scaffold,
    load_project,
    load_traces,
    select_cut,
)

EXAMPLE_DIR = Path(__file__).resolve().parents[1]
TRACES = [
    (t, cut.turn)
    for t in load_traces(load_project(EXAMPLE_DIR).make_trace_source()).traces
    if (cut := select_cut(t)) is not None and cut.turn is not None
]


@pytest.fixture(scope="module")
def env() -> Iterator[Any]:
    """The project's environment, set up once per module."""
    environment = load_project(EXAMPLE_DIR).make_environment()
    assert isinstance(environment, DraftingEnvironment)
    assert isinstance(environment, FixtureBuilder)
    environment.setup()
    try:
        yield environment
    finally:
        environment.teardown()


@pytest.mark.parametrize(("trace", "turn"), TRACES, ids=[t.id for t, _ in TRACES])
def test_reads_return_what_was_recorded_on_the_rebuilt_fixtures(
    env: Any, trace: Trace, turn: int
) -> None:
    description = env.describe()
    scaffold = build_scaffold(trace, turn, description, env)
    env.reset(
        Scenario.model_validate(
            {
                "id": "fixture-check-001",
                "version": 1,
                "clock": scaffold.clock,
                "user": {"opening_message": "-", "goal": "-"},
                "fixtures": scaffold.fixtures,
                "expected": {"answer_facts": {"checked": True}},
            }
        )
    )
    writes = {t.name for t in description.tools if t.read_only is False}
    for call in trace.turns[turn].tool_calls:
        if call.name in writes:
            break
        assert env.call_tool(call.name, call.args).result == call.result, call.name


def test_customers_only_find_tickets_shows_get_ids_made_from_their_names(env: Any) -> None:
    trace, turn = next((t, n) for t, n in TRACES if t.id == "tr-001")
    fixtures = build_scaffold(trace, turn, env.describe(), env).fixtures
    assert sorted(c["id"] for c in fixtures["customers"]) == ["CU-berger-co", "CU-jana-berger"]
    assert {t["customer_id"] for t in fixtures["tickets"]} == {"CU-berger-co", "CU-jana-berger"}
