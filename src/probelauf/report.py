"""Terminal report for a comparison and its gate decision."""

from probelauf.compare import Comparison, Decision, Metrics, ScenarioComparison
from probelauf.store import Result, RunInfo

DETAIL_LINES = 3
"""Lines of a failing check's detail shown per check."""


def format_report(comparison: Comparison, decision: Decision) -> str:
    """Render a comparison and its decision as plain text.

    Sections: both runs and the changed axes, metrics side by side, the broke and fixed
    scenarios with the failing checks of one candidate repeat, the noise count, and the
    decision with its reasons.

    Args:
        comparison (Comparison): From :func:`~probelauf.compare.compare`.
        decision (Decision): From :func:`~probelauf.compare.gate`.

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

    for cls in ("broke", "fixed"):
        group = c.of_class(cls)
        lines += ["", f"{cls} ({len(group)})"]
        for s in group:
            lines.append(f"  {s.scenario_id}   {_counts(s)}")
            if cls == "broke":
                lines += _failing_checks(c.candidate.results, s.scenario_id)

    noise, missing = c.of_class("noise"), c.of_class("missing")
    lines += ["", f"noise      {len(noise)} scenario(s)"]
    if noise:
        lines += [f"  {s.scenario_id}   {_counts(s)}" for s in noise]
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


def _failing_checks(results: list[Result], scenario_id: str) -> list[str]:
    """The failed checks of the first failing candidate repeat of a scenario."""
    failed = next((r for r in results if r.scenario_id == scenario_id and r.status == "fail"), None)
    if failed is None:
        return []
    lines = [f"    repeat #{failed.repeat}:"]
    for check in failed.checks:
        if check.passed:
            continue
        detail = (check.detail or "").splitlines()
        shown = detail[:DETAIL_LINES]
        if len(detail) > DETAIL_LINES:
            shown.append(f"… {len(detail) - DETAIL_LINES} more line(s)")
        lines.append(f"      {check.name}: {shown[0] if shown else ''}")
        lines += [f"        {line}" for line in shown[1:]]
    return lines
