import re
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
    format_report,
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
    comparison = compare(baseline, candidate)

    report = format_report(comparison)

    lines = report.splitlines()
    assert lines[0].startswith("baseline   20261108-120000-baseline-0001  config baseline@aaaaaaa")
    assert lines[1].startswith(
        "candidate  20261108-130000-candidate-0002  config candidate@bbbbbbb"
    )
    assert "benchmark  v1" in lines
    assert "changed    config and environment" in lines
    assert "warning    both config and environment changed — flips can't be attributed" in lines
    assert "success    50% → 67% (+17 pp)" in lines
    assert "forbidden  none" in lines
    assert "success rate       50.0%      66.7%" in lines
    assert "pass^k             33.3%      66.7%" in lines
    assert "broke (1)" in lines and "fixed (1)" in lines
    i = lines.index("  broke   pass 2/2 → pass 0/2")
    assert lines[i + 1 : i + 5] == [
        "    candidate #1  fail  answer_facts",
        "      answer_facts: unpaid: expected {A}, got {B}",
        "    candidate #2  fail  answer_facts",
        "    → probelauf show 20261108-130000-candidate-0002 broke --failed",
    ]
    assert "noise (1)" in lines
    j = lines.index("  noisy   pass 1/2 → pass 2/2")
    assert lines[j + 1 : j + 4] == [
        "    baseline #2  fail  answer_facts",
        "      answer_facts: unpaid: expected {A}, got {B}",
        "    → probelauf show 20261108-120000-baseline-0001 noisy --failed",
    ]
    assert "worse (0)" in lines
    assert not any(line.startswith("decision") for line in lines)


def test_report_lists_forbidden_calls_and_noise_that_got_worse() -> None:
    baseline = _run({"dropped": ["pass"] * 3, "steady": ["pass", "fail", "pass"]})
    candidate = _run(
        {"dropped": ["pass", "fail", "fail"], "steady": ["pass", "fail", "pass"]},
        forbidden=("dropped",),
        **CANDIDATE,
    )

    lines = format_report(compare(baseline, candidate)).splitlines()

    assert "success    83% → 50% (-33 pp)" in lines
    i = lines.index('forbidden  dropped #1  send_reminder({"id": 1})')
    assert lines[i + 1 : i + 3] == [
        '           dropped #2  send_reminder({"id": 1})',
        '           dropped #3  send_reminder({"id": 1})',
    ]
    j = lines.index("worse (1)")
    assert lines[j + 1] == "  dropped   pass 3/3 → pass 1/3"
    assert lines[j + 2].startswith("    candidate #2  fail")
    k = lines.index("noise (1)")
    assert lines[k + 1] == "  steady   pass 2/3 → pass 2/3"


def test_report_caps_failed_repeats_and_shows_errors() -> None:
    candidate = _run({"s": ["fail"] * 11 + ["error"]}, **CANDIDATE)
    comparison = compare(_run({"s": ["pass"] * 3}), candidate)

    lines = format_report(comparison).splitlines()

    listed = [line for line in lines if line.startswith("    candidate #")]
    assert len(listed) == 10
    assert "    candidate … 2 more" in lines

    errors = _run({"s": ["pass", "error", "fail"]}, **CANDIDATE)
    noisy = compare(_run({"s": ["pass", "pass"]}), errors)
    lines = format_report(noisy).splitlines()
    assert "    candidate #2  error  boom" in lines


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

    report = format_report(comparison)

    assert re.search(r"steps/attempt\s+2\.0\s+3\.0  \+50%", report)
    assert re.search(r"tokens/attempt\s+1,000\s+2,000  \+100%", report)
    assert re.search(r"cost\s+0\.0200\s+0\.0600  \+200%", report)
    assert comparison.candidate_metrics.mean_tokens == 2_000
    report_json = compare_report(comparison)
    assert report_json.candidate.metrics.mean_steps == 3
