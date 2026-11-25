"""Terminal report for a comparison and its gate decision."""

from probelauf.comparing.compare import (
    Comparison,
    Decision,
    Metrics,
    ScenarioClass,
    ScenarioComparison,
)
from probelauf.project.store import Result, RunInfo

DETAIL_LINES = 3
"""Lines of a failing check's detail shown per check."""

MAX_REPEAT_LINES = 10
"""Failing repeats listed per run and scenario before the rest is summarized."""


def format_report(comparison: Comparison, decision: Decision) -> str:
    """Render a comparison and its decision as plain text.

    Sections: both runs and the changed axes, metrics side by side, the broke, fixed and
    noise scenarios, and the decision with its reasons. For broke and noise scenarios, every
    repeat that didn't pass is listed with its failed checks, the first one per run in
    detail, followed by the ``probelauf show`` command that opens those transcripts.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.
        decision (Decision): From :func:`~probelauf.comparing.compare.gate`.

    Returns:
        str: The report, without a trailing newline.
    """
    c = comparison
    lines = [
        f"baseline   {_describe_run(c.baseline.info)}",
        f"candidate  {_describe_run(c.candidate.info)}",
        f"benchmark  {_benchmarks(c)}",
        f"changed    {_axes(c)}",
        *(f"warning    {w}" for w in c.warnings),
        *(f"invalid    {r}" for r in c.invalid_reasons),
        "",
        f"{'':<14}{'baseline':>10}{'candidate':>11}",
        *_metric_rows(c.baseline_metrics, c.candidate_metrics),
    ]

    groups: tuple[tuple[ScenarioClass, tuple[str, ...]], ...] = (
        ("broke", ("candidate",)),
        ("fixed", ()),
        ("noise", ("baseline", "candidate")),
    )
    for cls, sides in groups:
        group = c.of_class(cls)
        lines += ["", f"{cls} ({len(group)})"]
        for s in group:
            lines.append(f"  {s.scenario_id}   {_counts(s)}")
            for side in sides:
                run = c.baseline if side == "baseline" else c.candidate
                lines += _failed_repeats(side, run.results, run.info.run_id, s.scenario_id)

    missing = c.of_class("missing")
    if missing:
        lines.append(f"missing    {', '.join(s.scenario_id for s in missing)}")

    lines += ["", f"decision   {decision.code} {decision.name}"]
    lines += [f"  - {r}" for r in decision.reasons]
    return "\n".join(lines)


def _describe_run(info: RunInfo) -> str:
    return (
        f"{info.run_id}  config {info.config.name}@{info.config.sha256[:7]}  "
        f"env {info.environment_version[:12]}  k={info.k}"
    )


def _benchmarks(c: Comparison) -> str:
    a, b = c.baseline.info.benchmark, c.candidate.info.benchmark
    return a if a == b else f"{a} vs {b}"


def _axes(c: Comparison) -> str:
    changed = [
        name
        for name, flag in (("config", c.config_changed), ("environment", c.environment_changed))
        if flag
    ]
    return " and ".join(changed) if changed else "nothing (same config and environment)"


def _metric_rows(a: Metrics, b: Metrics) -> list[str]:
    def pct(value: float | None) -> str:
        return "–" if value is None else f"{value:.1%}"

    return [
        f"{'success rate':<14}{pct(a.success_rate):>10}{pct(b.success_rate):>11}",
        f"{'pass^k':<14}{pct(a.pass_k):>10}{pct(b.pass_k):>11}",
        f"{'errors':<14}{a.errors:>10}{b.errors:>11}",
    ]


def _counts(s: ScenarioComparison) -> str:
    old, new = s.baseline, s.candidate
    return f"pass {old.passed}/{old.valid} → pass {new.passed}/{new.valid}"


def _failed_repeats(side: str, results: list[Result], run_id: str, scenario_id: str) -> list[str]:
    """Every repeat of one run and scenario that didn't pass; the first one in detail."""
    failed = [r for r in results if r.scenario_id == scenario_id and r.status != "pass"]
    if not failed:
        return []
    lines: list[str] = []
    for n, result in enumerate(failed[:MAX_REPEAT_LINES]):
        names = ", ".join(c.name for c in result.checks if not c.passed)
        summary = result.error if result.error else names
        lines.append(f"    {side} #{result.repeat}  {result.status}  {summary}")
        if n == 0:
            lines += _check_details(result)
    if len(failed) > MAX_REPEAT_LINES:
        lines.append(f"    {side} … {len(failed) - MAX_REPEAT_LINES} more")
    lines.append(f"    → probelauf show {run_id} {scenario_id} --failed")
    return lines


def _check_details(result: Result) -> list[str]:
    """The failed checks of one result, with their details cut to :data:`DETAIL_LINES`."""
    lines: list[str] = []
    for check in result.checks:
        if check.passed:
            continue
        detail = check.detail.splitlines() if check.detail else []
        shown = detail[:DETAIL_LINES]
        if len(detail) > DETAIL_LINES:
            shown.append(f"… {len(detail) - DETAIL_LINES} more line(s)")
        lines.append(f"      {check.name}: {shown[0] if shown else ''}")
        lines += [f"        {line}" for line in shown[1:]]
    return lines
