"""Hypothesis strategies for valid scenarios, snapshots, results and runs."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from hypothesis import strategies as st

from probelauf import (
    ConfigRef,
    Expected,
    Result,
    Run,
    RunInfo,
    Scenario,
    StatePredicate,
    Status,
    UserSpec,
)
from probelauf.core.constants import SCENARIO_ID_MAX_LENGTH, SCENARIO_ID_PATTERN
from probelauf.core.scenario import Fact, Row, Scalar

names = st.from_regex(r"\A[a-z][a-z0-9_]{0,8}\Z")
"""Table, column and fact names."""

scenario_ids = st.from_regex(SCENARIO_ID_PATTERN.replace("^", r"\A").replace("$", r"\Z")).filter(
    lambda s: len(s) <= SCENARIO_ID_MAX_LENGTH
)
"""Valid scenario ids."""

texts = st.text(max_size=20)
"""Any text, including empty and unusual characters."""

numbers = st.one_of(
    st.integers(-(10**9), 10**9), st.floats(-1e9, 1e9, allow_nan=False, allow_infinity=False)
)
"""Ints and finite floats of moderate size."""

scalars: st.SearchStrategy[Scalar] = st.one_of(st.none(), st.booleans(), numbers, texts)
"""Values in fixture rows and state predicates."""

iso_dates = st.dates().map(lambda d: d.isoformat()) | st.datetimes().map(lambda d: d.isoformat())
"""Date and timestamp strings, which YAML would otherwise read as dates."""

rows: st.SearchStrategy[Row] = st.dictionaries(names, scalars | iso_dates, max_size=4)
"""One fixture or snapshot row."""

snapshots = st.dictionaries(names, st.lists(rows, max_size=4), max_size=3)
"""Table name to rows: fixtures and snapshots."""

facts: st.SearchStrategy[Fact] = st.one_of(
    st.booleans(),
    numbers,
    texts,
    st.lists(texts, max_size=4),
    st.lists(numbers, max_size=4),
)
"""Expected fact values."""

clocks = st.builds(
    lambda d, minutes: d.replace(tzinfo=timezone(timedelta(minutes=minutes))),
    st.datetimes(datetime(2000, 1, 1), datetime(2100, 1, 1)),
    st.integers(-12 * 60, 14 * 60),
)
"""Aware datetimes with any fixed UTC offset."""

predicates = st.builds(
    StatePredicate,
    table=names,
    where=st.dictionaries(names, scalars, min_size=1, max_size=2),
    equals=st.dictionaries(names, scalars, min_size=1, max_size=2),
) | st.builds(
    StatePredicate,
    table=names,
    where=st.dictionaries(names, scalars, min_size=1, max_size=2),
    absent=st.just(True),
)
"""Valid end state predicates of both modes."""


@st.composite
def expectations(draw: st.DrawFn) -> Expected:
    """Valid ``expected`` blocks: at least one check, never both state checks."""
    answer_facts = draw(st.none() | st.dictionaries(names, facts, min_size=1, max_size=3))
    state = draw(st.sampled_from(["unchanged", "end_state", "none"]))
    if state == "none" and answer_facts is None:
        state = "unchanged"
    return Expected(
        answer_facts=answer_facts,
        state_unchanged=state == "unchanged",
        end_state=draw(st.lists(predicates, min_size=1, max_size=3))
        if state == "end_state"
        else None,
        tools_forbidden=draw(st.lists(names, max_size=3)),
        max_steps=draw(st.none() | st.integers(1, 20)),
    )


scenarios = st.builds(
    Scenario,
    id=scenario_ids,
    version=st.integers(1, 1000),
    clock=clocks,
    user=st.builds(
        UserSpec,
        opening_message=st.text(min_size=1, max_size=40),
        goal=st.text(min_size=1, max_size=20),
    ),
    fixtures=snapshots,
    expected=expectations(),
)
"""Valid scenarios without history or origin."""

statuses: st.SearchStrategy[Status] = st.sampled_from(["pass", "fail", "error"])
"""Result statuses."""

outcomes = st.dictionaries(scenario_ids, st.lists(statuses, min_size=1, max_size=5), max_size=6)
"""Scenario id to the statuses of its repeats, the shape of a run."""


def make_run(outcomes: dict[str, list[Status]], config: str = "baseline", env: str = "e1") -> Run:
    """Build a run on benchmark ``v1`` with the given statuses per scenario.

    Args:
        outcomes (dict[str, list[Status]]): Scenario id to the status of each repeat.
        config (str): Config name; its hash is derived from it.
        env (str): Environment version.

    Returns:
        Run: The run, not written to disk.
    """
    results = [
        Result(
            scenario_id=sid,
            scenario_version=1,
            repeat=repeat,
            status=status,
            error="boom" if status == "error" else None,
            duration_s=1.0,
        )
        for sid, statuses in outcomes.items()
        for repeat, status in enumerate(statuses, 1)
    ]
    info = RunInfo(
        run_id=f"20260101-000000-{config}-0000",
        benchmark="v1",
        config=ConfigRef(name=config, sha256=config.encode().hex().ljust(8, "0")),
        environment_version=env,
        k=max((len(s) for s in outcomes.values()), default=1),
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        probelauf_version="0.1.0",
    )
    return Run(info=info, results=results, path=Path("/nonexistent"))
