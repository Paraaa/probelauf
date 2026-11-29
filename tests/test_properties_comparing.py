"""Property tests for comparing runs: self comparison, swapping, errors."""

from hypothesis import given
from hypothesis import strategies as st
from strategies import make_run, outcomes, scenario_ids

from probelauf import ScenarioClass, Status, compare

MIRROR: dict[ScenarioClass, ScenarioClass] = {
    "broke": "fixed",
    "fixed": "broke",
    "stable_pass": "stable_pass",
    "stable_fail": "stable_fail",
    "noise": "noise",
    "missing": "missing",
}


def _classes(a: dict[str, list[Status]], b: dict[str, list[Status]]) -> dict[str, ScenarioClass]:
    comparison = compare(make_run(a), make_run(b, config="candidate"))
    return {s.scenario_id: s.cls for s in comparison.scenarios}


@given(outcomes)
def test_a_run_compared_with_itself_shows_no_change(run: dict[str, list[Status]]) -> None:
    comparison = compare(make_run(run), make_run(run))
    assert not comparison.of_class("broke") and not comparison.of_class("fixed")
    assert comparison.got_worse == []
    assert comparison.baseline_metrics == comparison.candidate_metrics
    assert not comparison.config_changed and not comparison.environment_changed


@given(outcomes, outcomes)
def test_swapping_the_runs_mirrors_every_class(
    a: dict[str, list[Status]], b: dict[str, list[Status]]
) -> None:
    forward, backward = _classes(a, b), _classes(b, a)
    assert backward == {sid: MIRROR[cls] for sid, cls in forward.items()}


@given(outcomes, outcomes)
def test_a_scenario_never_got_worse_in_both_directions(
    a: dict[str, list[Status]], b: dict[str, list[Status]]
) -> None:
    worse = {s.scenario_id for s in compare(make_run(a), make_run(b, "c")).got_worse}
    back = {s.scenario_id for s in compare(make_run(b), make_run(a, "c")).got_worse}
    assert not worse & back


@st.composite
def with_errors(draw: st.DrawFn) -> tuple[dict[str, list[Status]], dict[str, list[Status]]]:
    """A run, and the same run with error results inserted anywhere."""
    run = draw(outcomes)
    noisy = {}
    for sid, statuses in run.items():
        extra = draw(st.integers(0, 3))
        positions = draw(st.lists(st.integers(0, len(statuses)), min_size=extra, max_size=extra))
        merged: list[Status] = list(statuses)
        for p in sorted(positions, reverse=True):
            merged.insert(p, "error")
        noisy[sid] = merged
    return run, noisy


@given(with_errors(), outcomes)
def test_errors_never_change_a_class(
    runs: tuple[dict[str, list[Status]], dict[str, list[Status]]], other: dict[str, list[Status]]
) -> None:
    clean, noisy = runs
    assert _classes(clean, other) == _classes(noisy, other)
    assert _classes(other, clean) == _classes(other, noisy)


@given(outcomes, scenario_ids)
def test_a_scenario_on_one_side_only_is_missing(run: dict[str, list[Status]], extra: str) -> None:
    other: dict[str, list[Status]] = {**run, extra: ["pass"]}
    if extra not in run:
        assert _classes(run, other)[extra] == "missing"
