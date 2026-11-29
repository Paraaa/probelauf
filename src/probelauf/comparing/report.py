"""Terminal reports: a comparison, runs and single attempts."""

from collections import Counter
from typing import Any

from probelauf._text import change, number, shorten, to_json
from probelauf.comparing.compare import (
    Comparison,
    Metrics,
    ScenarioComparison,
    metrics,
)
from probelauf.comparing.constants import DETAIL_LINES, MAX_REPEAT_LINES
from probelauf.project.store import Result, Run, RunInfo, Transcript
from probelauf.running.grade import diff_snapshots


def format_report(comparison: Comparison) -> str:
    """Render a comparison as plain text.

    Sections: both runs, the changed axes and warnings; the change in success rate and every
    forbidden tool call the candidate made; the metrics side by side; then the scenarios that
    broke, the ``noise`` scenarios that got worse, the fixed ones and the rest of ``noise``.
    For broke and worse scenarios, every candidate repeat that didn't pass is listed with its
    failed checks, the first one in detail, followed by the ``probelauf show`` command that
    opens those transcripts; for the rest of ``noise``, both sides are.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.

    Returns:
        str: The report, without a trailing newline.
    """
    c = comparison
    lines = [
        f"baseline   {_describe_run(c.baseline.info)}",
        f"candidate  {_describe_run(c.candidate.info)}",
        f"benchmark  {c.baseline.info.benchmark}",
        f"changed    {_axes(c)}",
        *(f"warning    {w}" for w in c.warnings),
        "",
        f"success    {_rate_change(c.baseline_metrics, c.candidate_metrics)}",
        *_forbidden_lines(c),
        "",
        f"{'':<14}{'baseline':>10}{'candidate':>11}",
        *_metric_rows(c.baseline_metrics, c.candidate_metrics),
        *(
            f"{'errors by type':<14}{side:>10}  {types}"
            for side, run in (("baseline", c.baseline), ("candidate", c.candidate))
            if (types := error_types(run.results))
        ),
    ]

    worse = c.got_worse
    groups: tuple[tuple[str, list[ScenarioComparison], tuple[str, ...]], ...] = (
        ("broke", c.of_class("broke"), ("candidate",)),
        ("worse", worse, ("candidate",)),
        ("fixed", c.of_class("fixed"), ()),
        ("noise", [s for s in c.of_class("noise") if s not in worse], ("baseline", "candidate")),
    )
    for title, group, sides in groups:
        lines += ["", f"{title} ({len(group)})"]
        for s in group:
            lines.append(f"  {s.scenario_id}   {_counts(s)}")
            for side in sides:
                run = c.baseline if side == "baseline" else c.candidate
                lines += _failed_repeats(side, run.results, run.info.run_id, s.scenario_id)

    missing = c.of_class("missing")
    if missing:
        lines += ["", f"missing    {', '.join(s.scenario_id for s in missing)}"]
    return "\n".join(lines)


def _rate_change(baseline: Metrics, candidate: Metrics) -> str:
    """The success rate as ``93% → 64% (-29 pp)``; without the change if a rate is missing."""
    a, b = baseline.success_rate, candidate.success_rate
    text = f"{_rate(a)} → {_rate(b)}"
    return text if a is None or b is None else f"{text} ({round((b - a) * 100):+d} pp)"


def _forbidden_lines(c: Comparison) -> list[str]:
    """One line per forbidden tool call of the candidate, or one saying there were none."""
    if not c.forbidden_calls:
        return ["forbidden  none"]
    return [
        f"{'forbidden' if n == 0 else '':<11}{f.scenario_id} #{f.repeat}  {f.detail}"
        for n, f in enumerate(c.forbidden_calls)
    ]


def _describe_run(info: RunInfo) -> str:
    return (
        f"{info.run_id}  config {info.config.name}@{info.config.sha256[:7]}  "
        f"env {info.environment_version[:12]}  k={info.k}"
    )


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

    rows = [
        f"{'success rate':<14}{pct(a.success_rate):>10}{pct(b.success_rate):>11}",
        f"{'pass^k':<14}{pct(a.pass_k):>10}{pct(b.pass_k):>11}",
        f"{'errors':<14}{a.errors:>10}{b.errors:>11}",
    ]
    rows += [
        f"{label:<14}{number(x, fmt):>10}{number(y, fmt):>11}{change(x, y)}"
        for label, x, y, fmt in cost_rows(a, b)
    ]
    return rows


def error_types(results: list[Result]) -> str:
    """Count a run's errors by their type, most frequent first.

    Results written before the type was recorded count as ``unknown``.

    Args:
        results (list[Result]): The run's results.

    Returns:
        str: E.g. ``"3× AgentError, 1× ResetError"``, or ``""`` if there are no errors.
    """
    counts = Counter(r.error_type or "unknown" for r in results if r.error is not None)
    return ", ".join(
        f"{n}× {name}" for name, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    )


def cost_rows(a: Metrics, b: Metrics) -> list[tuple[str, float | None, float | None, str]]:
    """The cost metrics of two runs that either run has: label, values and number format.

    Args:
        a (Metrics): The baseline's metrics.
        b (Metrics): The candidate's metrics.

    Returns:
        list[tuple[str, float | None, float | None, str]]: Steps, tokens and time per
        attempt, and the total cost.
    """
    rows = [
        ("steps/attempt", a.mean_steps, b.mean_steps, ".1f"),
        ("tokens/attempt", a.mean_tokens, b.mean_tokens, ",.0f"),
        ("time/attempt", a.mean_duration_s, b.mean_duration_s, ".1f"),
        ("cost", a.cost, b.cost, ".4f"),
    ]
    return [r for r in rows if r[1] is not None or r[2] is not None]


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
        summary = result.error_label or names
        lines.append(f"    {side} #{result.repeat}  {result.status}  {summary}")
        if n == 0:
            lines += _check_details(result)
    if len(failed) > MAX_REPEAT_LINES:
        lines.append(f"    {side} … {len(failed) - MAX_REPEAT_LINES} more")
    lines.append(f"    → probelauf show {run_id} {scenario_id} --failed")
    return lines


def _check_details(result: Result) -> list[str]:
    """The failed checks of one result, details cut to :data:`~.constants.DETAIL_LINES`."""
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


def format_run(run: Run) -> str:
    """Render a run's metadata, metrics and the statuses of every scenario.

    Args:
        run (Run): From :func:`~probelauf.project.store.load_run`.

    Returns:
        str: The summary, without a trailing newline.
    """
    info, m = run.info, metrics(run.results)
    lines = [
        f"run        {info.run_id} ({_state(info)})",
        f"config     {info.config.name}@{info.config.sha256[:7]}",
        f"benchmark  {info.benchmark}",
        f"env        {info.environment_version}",
        f"extractor  {info.extractor_model or '–'}",
        f"k          {info.k}",
        f"success    {_rate(m.success_rate)}  pass^k {_rate(m.pass_k)}  errors {m.errors}",
        *([f"errors     {types}"] if (types := error_types(run.results)) else []),
        *(
            [f"usage      {'  '.join(f'{label} {number(x, fmt)}' for label, x, _, fmt in costs)}"]
            if (costs := cost_rows(m, m))
            else []
        ),
        "",
    ]
    by_scenario: dict[str, list[Result]] = {}
    for r in run.results:
        by_scenario.setdefault(r.scenario_id, []).append(r)
    width = max((len(s) for s in by_scenario), default=0)
    for sid, results in by_scenario.items():
        statuses = " ".join(r.status for r in results)
        failed = sorted({c.name for r in results for c in r.checks if not c.passed})
        suffix = f"  failed: {', '.join(failed)}" if failed else ""
        lines.append(f"{sid:<{width}}  {statuses}{suffix}")
    return "\n".join(lines)


def format_run_line(run: Run) -> str:
    """Render a run's id and metrics on one line.

    Args:
        run (Run): From :func:`~probelauf.project.store.load_run`.

    Returns:
        str: E.g. ``"<run id>: success rate 83%, pass^k 67%, 0 error(s)"``.
    """
    m = metrics(run.results)
    return (
        f"{run.info.run_id}: success rate {_rate(m.success_rate)}, pass^k {_rate(m.pass_k)}, "
        f"{m.errors} error(s)"
    )


def format_run_list(runs: list[Run]) -> str:
    """Render runs as a table: id, config, benchmark, environment, k and success rate.

    Args:
        runs (list[Run]): The runs, in the order to show them.

    Returns:
        str: The table with a header line, or ``"no runs"``.
    """
    if not runs:
        return "no runs"
    width = max(len(r.info.run_id) for r in runs)
    lines = [f"{'run':<{width}}  {'config':<12} {'benchmark':<10} {'env':<12} {'k':>2} success"]
    for run in runs:
        info, m = run.info, metrics(run.results)
        state = "" if info.complete else f"  {_state(info)}"
        lines.append(
            f"{info.run_id:<{width}}  {info.config.name:<12} {info.benchmark:<10} "
            f"{info.environment_version[:12]:<12} {info.k:>2} {_rate(m.success_rate):>7}{state}"
        )
    return "\n".join(lines)


def format_attempt(result: Result, transcript: Transcript | None) -> str:
    """Render one attempt: its checks, then the conversation, tool calls, facts and state diff.

    Args:
        result (Result): The attempt's result.
        transcript (Transcript | None): Its transcript, ``None`` if there is none.

    Returns:
        str: The attempt, ending with an empty line.
    """
    lines = [
        f"=== {result.scenario_id} #{result.repeat}  {result.status}  {result.duration_s:.1f}s"
    ]
    if result.error:
        lines.append(f"error: {result.error_label}")
    if result.usage is not None:
        u = result.usage
        cost = f", cost {u.cost:.4f}" if u.cost is not None else ""
        lines.append(
            f"usage: {u.input_tokens:,} in, {u.output_tokens:,} out, "
            f"{u.model_calls} model call(s){cost}"
        )
    for check in result.checks:
        mark = "pass" if check.passed else "FAIL"
        lines.append(f"  {mark}  {check.name}" + (f": {check.detail}" if check.detail else ""))
    if transcript is None:
        return "\n".join([*lines, "  (no transcript)", ""])
    lines.append("")
    for message in transcript.history:
        for call in message.tool_calls:
            outcome = f"error: {call.error}" if call.error else _short(call.result)
            lines.append(f"  tool:  {call.name}({_short(call.args)}) → {outcome}   (history)")
        label = "user: " if message.role == "user" else "agent:"
        lines.append(f"  {label} {message.content}   (history)")
    lines.append(f"  user:  {transcript.opening_message}")
    for call in transcript.tool_calls:
        outcome = f"error: {call.error}" if call.error else _short(call.result)
        lines.append(f"  tool:  {call.name}({_short(call.args)}) → {outcome}")
    lines.append(f"  reply: {transcript.reply}")
    if transcript.extracted_facts is not None:
        lines.append(f"  facts: {_short(transcript.extracted_facts)}")
    if transcript.snapshot_before is not None and transcript.snapshot_after is not None:
        diff = diff_snapshots(transcript.snapshot_before, transcript.snapshot_after)
        lines.append("  state: " + ("unchanged" if not diff else "\n         ".join(diff)))
    return "\n".join([*lines, ""])


def _state(info: RunInfo) -> str:
    return "complete" if info.complete else ("interrupted" if info.interrupted else "unfinished")


def _rate(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def _short(value: Any) -> str:
    return shorten(to_json(value), 160)
