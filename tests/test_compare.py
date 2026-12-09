from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from probelauf import (
    Check,
    CompareError,
    ConfigRef,
    Result,
    Run,
    RunInfo,
    Status,
    Usage,
    compare,
    compare_report,
)
from probelauf.comparing.compare import metrics


def _run(
    outcomes: dict[str, list[Status]],
    *,
    benchmark: str = "v1",
    config: tuple[str, str] = ("baseline", "aaaaaaa1"),
    env: str = "env-1",
    forbidden: tuple[str, ...] = (),
    run_id: str = "20261108-120000-baseline-0001",
) -> Run:
    """A run with the given statuses per scenario, e.g. ``{"s1": ["pass", "fail"]}``.

    Failed results get a failing ``answer_facts`` check, plus a failing ``tools_forbidden``
    check if the scenario is listed in ``forbidden``.
    """
    results: list[Result] = []
    for sid, statuses in outcomes.items():
        for repeat, status in enumerate(statuses, 1):
            checks: list[Check] = []
            if status == "fail":
                checks.append(
                    Check(name="answer_facts", passed=False, detail="unpaid: expected {A}, got {B}")
                )
            if sid in forbidden:
                checks.append(
                    Check(name="tools_forbidden", passed=False, detail='send_reminder({"id": 1})')
                )
            results.append(
                Result(
                    scenario_id=sid,
                    scenario_version=1,
                    repeat=repeat,
                    status=status,
                    checks=checks,
                    error="boom" if status.endswith("error") else None,
                    duration_s=1.0,
                )
            )
    k = max((len(v) for v in outcomes.values()), default=1)
    info = RunInfo(
        run_id=run_id,
        benchmark=benchmark,
        config=ConfigRef(name=config[0], sha256=config[1]),
        environment_version=env,
        k=k,
        started_at=datetime(2026, 11, 8, 12, tzinfo=UTC),
        finished_at=datetime(2026, 11, 8, 12, 5, tzinfo=UTC),
        probelauf_version="0.1.0",
    )
    return Run(info=info, results=results, path=Path("/nonexistent"))


CANDIDATE: dict[str, Any] = {
    "config": ("candidate", "bbbbbbb2"),
    "run_id": "20261108-130000-candidate-0002",
}


def _classes(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, str]:
    return {
        s.scenario_id: s.cls
        for s in compare(_run(baseline), _run(candidate, **CANDIDATE)).scenarios
    }


# --- classification --------------------------------------------------------------------


def test_each_classification() -> None:
    baseline = {
        "broke": ["pass"] * 3,
        "fixed": ["fail"] * 3,
        "stable-pass": ["pass"] * 3,
        "stable-fail": ["fail"] * 3,
        "noise-before": ["pass", "fail", "pass"],
        "noise-after": ["pass"] * 3,
        "missing-errors": ["pass"] * 3,
        "missing-absent": ["pass"] * 3,
    }
    candidate = {
        "broke": ["fail"] * 3,
        "fixed": ["pass"] * 3,
        "stable-pass": ["pass"] * 3,
        "stable-fail": ["fail"] * 3,
        "noise-before": ["pass"] * 3,
        "noise-after": ["pass", "fail", "fail"],
        "missing-errors": ["error"] * 3,
    }
    assert _classes(baseline, candidate) == {
        "broke": "broke",
        "fixed": "fixed",
        "stable-pass": "stable_pass",
        "stable-fail": "stable_fail",
        "noise-before": "noise",
        "noise-after": "noise",
        "missing-errors": "missing",
        "missing-absent": "missing",
    }


def test_errors_are_excluded_from_classification() -> None:
    assert _classes({"s": ["pass", "error", "pass"]}, {"s": ["fail", "error", "fail"]}) == {
        "s": "broke"
    }


def test_different_k_on_each_side() -> None:
    assert _classes({"s": ["pass"] * 5}, {"s": ["fail"]}) == {"s": "broke"}
    assert _classes({"s": ["fail"]}, {"s": ["pass", "pass", "fail"]}) == {"s": "noise"}


def test_outcome_counts() -> None:
    (s,) = compare(
        _run({"s": ["pass", "fail", "error"]}), _run({"s": ["pass"]}, **CANDIDATE)
    ).scenarios
    assert (s.baseline.passed, s.baseline.failed, s.baseline.errors, s.baseline.valid) == (
        1,
        1,
        1,
        2,
    )


# --- validity, axes and warnings------------------------------------------------------------


def test_axis_detection_and_both_changed_warning() -> None:
    base = _run({"s": ["pass"]})

    same = compare(base, _run({"s": ["pass"]}))
    assert (same.config_changed, same.environment_changed, same.warnings) == (False, False, [])

    sha_only = compare(base, _run({"s": ["pass"]}, config=("baseline", "ccccccc3")))
    assert sha_only.config_changed and not sha_only.environment_changed

    env_only = compare(base, _run({"s": ["pass"]}, env="env-2"))
    assert env_only.environment_changed and not env_only.config_changed and not env_only.warnings

    both = compare(base, _run({"s": ["pass"]}, env="env-2", **CANDIDATE))
    assert both.warnings == ["both config and environment changed — flips can't be attributed"]


@pytest.mark.parametrize(
    ("a", "b", "reason"),
    [
        ("v1", "v2", "different benchmarks: v1 vs v2"),
        ("draft", "draft", "draft runs can't be compared"),
        ("v1", "draft", "draft runs can't be compared"),
    ],
)
def test_comparison_needs_the_same_released_benchmark(a: str, b: str, reason: str) -> None:
    with pytest.raises(CompareError, match=f"^{reason}"):
        compare(_run({"s": ["pass"]}, benchmark=a), _run({"s": ["pass"]}, benchmark=b))


def test_warns_above_ten_percent_errors_on_either_side() -> None:
    clean: dict[str, list[Status]] = {f"s{i}": ["pass"] for i in range(9)}
    exactly_ten: dict[str, list[Status]] = {
        **clean,
        "s0": ["pass", "error"],
    }  # 1 in 10
    above_ten: dict[str, list[Status]] = {**clean, "s0": ["pass", "error", "error"]}  # 2 in 11
    assert compare(_run(clean), _run(exactly_ten, **CANDIDATE)).warnings == []
    warnings = compare(_run(above_ten), _run(above_ten, **CANDIDATE)).warnings
    assert warnings == [
        f"2 of 11 {side} results are errors (more than 10%); the comparison may not hold"
        for side in ("baseline", "candidate")
    ]
    assert compare(_run(clean), _run({}, **CANDIDATE)).warnings == ["the candidate has no results"]


def test_metrics() -> None:
    m = metrics(
        _run({"a": ["pass", "pass"], "b": ["pass", "fail"], "c": ["pass", "error"]}).results
    )
    assert m.success_rate == pytest.approx(4 / 5)
    assert m.pass_k == pytest.approx(1 / 2)  # c has an error: unknown, left out
    assert (m.errors, m.results) == (1, 6)
    only_errors = metrics(_run({"a": ["error"], "b": ["pass", "error"]}).results)
    assert (only_errors.success_rate, only_errors.pass_k) == (1.0, None)
    empty = metrics([])
    assert (empty.success_rate, empty.pass_k) == (None, None)


# --- forbidden calls and scenarios that got worse ----------------------------------------


def test_every_forbidden_call_of_the_candidate_is_listed() -> None:
    candidate = _run({"s": ["pass", "fail", "fail"], "t": ["pass"]}, forbidden=("s",), **CANDIDATE)
    candidate.results[0] = candidate.results[0].model_copy(update={"checks": []})
    baseline = _run({"s": ["pass"] * 3, "t": ["pass"]}, forbidden=("t",))
    calls = compare(baseline, candidate).forbidden_calls
    assert [(f.scenario_id, f.repeat, f.detail) for f in calls] == [
        ("s", 2, 'send_reminder({"id": 1})'),
        ("s", 3, 'send_reminder({"id": 1})'),
    ]


def test_noise_that_got_worse() -> None:
    baseline: dict[str, list[Status]] = {
        "dropped": ["pass"] * 3,
        "slipped": ["pass", "pass", "fail"],
        "improved": ["pass", "fail", "fail"],
        "same": ["pass", "fail"],
        "broke": ["pass"] * 3,
    }
    candidate: dict[str, list[Status]] = {
        "dropped": ["pass", "fail", "fail"],
        "slipped": ["pass", "fail", "fail"],
        "improved": ["pass", "pass", "fail"],
        "same": ["fail", "pass"],
        "broke": ["fail"] * 3,
    }
    comparison = compare(_run(baseline), _run(candidate, **CANDIDATE))
    assert [s.scenario_id for s in comparison.got_worse] == ["dropped", "slipped"]
    assert {s.scenario_id: s.cls for s in comparison.got_worse} == {
        "dropped": "noise",
        "slipped": "noise",
    }


# --- report ----------------------------------------------------------------------------


def test_report() -> None:
    baseline = _run({"broke": ["pass"] * 2, "fixed": ["fail"] * 2, "noisy": ["pass", "fail"]})
    candidate = _run(
        {"broke": ["fail", "fail"], "fixed": ["pass", "pass"], "noisy": ["pass", "pass"]},
        env="env-2",
        **CANDIDATE,
    )

    report = compare_report(compare(baseline, candidate))

    assert report.baseline.run_id == "20261108-120000-baseline-0001"
    assert (report.candidate.config, report.candidate.config_sha256[:7]) == (
        "candidate",
        "bbbbbbb",
    )
    assert report.benchmark == "v1"
    assert report.config_changed and report.environment_changed
    assert report.warnings == ["both config and environment changed — flips can't be attributed"]
    assert report.forbidden_calls == []
    assert round(report.baseline.metrics.success_rate or 0, 3) == 0.5
    assert round(report.candidate.metrics.pass_k or 0, 3) == 0.667
    assert [s.id for s in report.of_class("broke")] == ["broke"]
    assert [s.id for s in report.of_class("fixed")] == ["fixed"]
    broke = report.of_class("broke")[0]
    assert (broke.baseline.passed, broke.candidate.failed) == (2, 2)
    failed = [(f.run, f.repeat, f.status) for f in broke.failed_attempts]
    assert failed == [("candidate", 1, "fail"), ("candidate", 2, "fail")]
    check = broke.failed_attempts[0].failed_checks[0]
    assert (check.name, check.detail) == ("answer_facts", "unpaid: expected {A}, got {B}")
    noisy = report.of_class("noise")[0]
    assert noisy.id == "noisy" and not noisy.got_worse
    assert [(f.run, f.repeat) for f in noisy.failed_attempts] == [("baseline", 2)]


def test_report_lists_forbidden_calls_and_noise_that_got_worse() -> None:
    baseline = _run({"dropped": ["pass"] * 3, "steady": ["pass", "fail", "pass"]})
    candidate = _run(
        {"dropped": ["pass", "fail", "fail"], "steady": ["pass", "fail", "pass"]},
        forbidden=("dropped",),
        **CANDIDATE,
    )

    report = compare_report(compare(baseline, candidate))

    calls = [(f.scenario_id, f.repeat, f.detail) for f in report.forbidden_calls]
    assert calls == [("dropped", n, 'send_reminder({"id": 1})') for n in (1, 2, 3)]
    worse = [s.id for s in report.scenarios if s.got_worse]
    assert worse == ["dropped"]
    steady = next(s for s in report.scenarios if s.id == "steady")
    assert steady.cls == "noise" and not steady.got_worse


def test_report_records_every_failed_repeat_and_its_errors() -> None:
    candidate = _run({"s": ["fail"] * 11 + ["error"]}, **CANDIDATE)
    report = compare_report(compare(_run({"s": ["pass"] * 3}), candidate))

    failed = report.scenarios[0].failed_attempts
    assert [f.status for f in failed] == ["fail"] * 11 + ["error"]
    assert (failed[-1].error, failed[-1].error_type) == ("boom", None)
    assert report.candidate.metrics.error_types == {"unknown": 1}


def _with_usage(run: Run, tokens: int, steps: int, cost: float) -> Run:
    usage = Usage(input_tokens=tokens, model_calls=1, cost=cost)
    results = [r.model_copy(update={"usage": usage, "steps": steps}) for r in run.results]
    return Run(info=run.info, results=results, path=run.path)


def test_the_report_shows_cost_metrics_and_their_change() -> None:
    base = _with_usage(_run({"s1": ["pass", "pass"]}), tokens=1_000, steps=2, cost=0.01)
    cand = _with_usage(
        _run({"s1": ["pass", "pass"]}, **CANDIDATE), tokens=2_000, steps=3, cost=0.03
    )
    comparison = compare(base, cand)

    report = compare_report(comparison)

    a, b = report.baseline.metrics, report.candidate.metrics
    assert (a.mean_steps, b.mean_steps) == (2, 3)
    assert (a.mean_tokens, b.mean_tokens) == (1_000, 2_000)
    assert (round(a.cost or 0, 4), round(b.cost or 0, 4)) == (0.02, 0.06)
