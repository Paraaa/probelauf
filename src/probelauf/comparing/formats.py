"""Machine-readable and Markdown output: gate reports for CI and PR comments, runs as JSON.

The JSON shape of a comparison is :class:`GateReport`; its JSON schema is published as
``docs/public/schema/gate-report.json`` and checked against the model by a test.
"""

from pydantic import ConfigDict, Field

from probelauf._model import Model
from probelauf._text import change, number
from probelauf.comparing.compare import (
    Comparison,
    Decision,
    Metrics,
    Outcome,
    ScenarioClass,
    ScenarioComparison,
)
from probelauf.comparing.constants import GATE_REPORT_VERSION
from probelauf.comparing.report import cost_rows
from probelauf.project.store import Result, Run, RunInfo, Transcript


class MetricsReport(Model):
    """Summary numbers of one run, see :class:`~probelauf.comparing.compare.Metrics`.

    Attributes:
        success_rate (float | None): Passed results / valid results.
        pass_k (float | None): Scenarios that passed every repeat / scenarios.
        errors (int): ``env_error`` and ``harness_error`` results.
        results (int): All results.
        mean_steps (float | None): Tool calls per attempt.
        mean_duration_s (float | None): Wall time per attempt in seconds.
        mean_tokens (float | None): Input plus output tokens per attempt.
        cost (float | None): Total cost.
    """

    success_rate: float | None
    pass_k: float | None
    errors: int
    results: int
    mean_steps: float | None = None
    mean_duration_s: float | None = None
    mean_tokens: float | None = None
    cost: float | None = None


class RunSummary(Model):
    """One side of a comparison.

    Attributes:
        run_id (str): The run id.
        config (str): Agent config name.
        config_sha256 (str): Agent config hash.
        benchmark (str): Benchmark name, or ``draft``.
        environment_version (str): Environment version.
        k (int): Repeats per scenario.
        metrics (MetricsReport): The run's summary numbers.
    """

    run_id: str
    config: str
    config_sha256: str
    benchmark: str
    environment_version: str
    k: int
    metrics: MetricsReport


class OutcomeReport(Model):
    """One scenario's results in one run.

    Attributes:
        passed (int): ``pass`` results.
        failed (int): ``fail`` results.
        errors (int): ``env_error`` and ``harness_error`` results.
    """

    passed: int
    failed: int
    errors: int


class FailedAttempt(Model):
    """One repeat that didn't pass.

    Attributes:
        run (str): ``baseline`` or ``candidate``.
        repeat (int): 1-based repeat number.
        status (str): ``fail``, ``env_error`` or ``harness_error``.
        failed_checks (list[str]): Names of the checks that failed.
        error (str | None): The error message, for errors.
        error_type (str | None): The error's type, e.g. ``AgentError``, if it was recorded.
    """

    run: str
    repeat: int
    status: str
    failed_checks: list[str]
    error: str | None = None
    error_type: str | None = None


class ScenarioReport(Model):
    """One scenario, baseline against candidate.

    Attributes:
        id (str): The scenario id.
        cls (ScenarioClass): ``broke``, ``fixed``, ``stable_pass``, ``stable_fail``,
            ``noise`` or ``missing``. Serialized as ``class``.
        baseline (OutcomeReport): Results in the baseline.
        candidate (OutcomeReport): Results in the candidate.
        failed_attempts (list[FailedAttempt]): Repeats that didn't pass, on both sides.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_by_name=True)

    id: str
    cls: ScenarioClass = Field(alias="class")
    baseline: OutcomeReport
    candidate: OutcomeReport
    failed_attempts: list[FailedAttempt] = []


class DecisionReport(Model):
    """The gate's verdict.

    Attributes:
        code (int): ``0`` pass, ``1`` review, ``2`` block, ``3`` invalid; the exit code.
        name (str): ``pass``, ``review``, ``block`` or ``invalid``.
        reasons (list[str]): Why the gate chose this code.
    """

    code: int
    name: str
    reasons: list[str]


class GateReport(Model):
    """A comparison and its gate decision, as written by ``gate --format json``.

    Attributes:
        version (int): :data:`~probelauf.comparing.constants.GATE_REPORT_VERSION`.
        decision (DecisionReport): The verdict.
        baseline (RunSummary): The reference run.
        candidate (RunSummary): The run being judged.
        config_changed (bool): The agent config differs.
        environment_changed (bool): The environment version differs.
        warnings (list[str]): Caveats for reading the result.
        invalid_reasons (list[str]): Why the runs can't be compared, empty if they can.
        scenarios (list[ScenarioReport]): One entry per scenario in either run, by id.
    """

    version: int = GATE_REPORT_VERSION
    decision: DecisionReport
    baseline: RunSummary
    candidate: RunSummary
    config_changed: bool
    environment_changed: bool
    warnings: list[str]
    invalid_reasons: list[str]
    scenarios: list[ScenarioReport]


def gate_report(comparison: Comparison, decision: Decision) -> GateReport:
    """Build the machine-readable report of a comparison.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.
        decision (Decision): From :func:`~probelauf.comparing.compare.gate`.

    Returns:
        GateReport: The report; ``model_dump_json(by_alias=True)`` gives the JSON.
    """
    c = comparison
    return GateReport(
        decision=DecisionReport(code=decision.code, name=decision.name, reasons=decision.reasons),
        baseline=_run_summary(c.baseline.info, c.baseline_metrics),
        candidate=_run_summary(c.candidate.info, c.candidate_metrics),
        config_changed=c.config_changed,
        environment_changed=c.environment_changed,
        warnings=c.warnings,
        invalid_reasons=c.invalid_reasons,
        scenarios=[_scenario_report(c, s) for s in c.scenarios],
    )


def format_report_json(comparison: Comparison, decision: Decision) -> str:
    """Render a comparison and its decision as JSON, see :class:`GateReport`.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.
        decision (Decision): From :func:`~probelauf.comparing.compare.gate`.

    Returns:
        str: Indented JSON.
    """
    return gate_report(comparison, decision).model_dump_json(indent=2, by_alias=True)


def format_report_markdown(comparison: Comparison, decision: Decision) -> str:
    """Render a comparison and its decision as Markdown, e.g. for a pull request comment.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.
        decision (Decision): From :func:`~probelauf.comparing.compare.gate`.

    Returns:
        str: The Markdown, without a trailing newline.
    """
    c = comparison
    b, k = c.baseline.info, c.candidate.info
    changed = [
        n for n, f in (("config", c.config_changed), ("environment", c.environment_changed)) if f
    ]
    benchmark = b.benchmark if b.benchmark == k.benchmark else f"{b.benchmark} vs {k.benchmark}"
    lines = [
        f"## Probelauf gate: {decision.name} ({decision.code})",
        "",
        f"Benchmark `{benchmark}`, changed: {' and '.join(changed) or 'nothing'}.",
        "",
        "| | baseline | candidate |",
        "|---|---|---|",
        f"| run | `{b.run_id}` | `{k.run_id}` |",
        f"| config | `{b.config.name}@{b.config.sha256[:7]}` | "
        f"`{k.config.name}@{k.config.sha256[:7]}` |",
        f"| environment | `{b.environment_version[:12]}` | `{k.environment_version[:12]}` |",
        f"| k | {b.k} | {k.k} |",
        *_metric_rows(c.baseline_metrics, c.candidate_metrics),
    ]
    for title, items in (("Invalid", c.invalid_reasons), ("Warnings", c.warnings)):
        if items:
            lines += ["", f"**{title}**", "", *(f"- {item}" for item in items)]
    for cls in ("broke", "fixed", "noise", "missing"):
        group = c.of_class(cls)
        if not group:
            continue
        lines += [
            "",
            f"### {cls.capitalize()} ({len(group)})",
            "",
            "| scenario | baseline | candidate | failed checks |",
            "|---|---|---|---|",
        ]
        for s in group:
            checks = ", ".join(_failed_checks(c.candidate.results, s.scenario_id)) or "–"
            lines.append(
                f"| `{s.scenario_id}` | {_counts(s.baseline)} | {_counts(s.candidate)} | {checks} |"
            )
    lines += ["", "**Decision**", "", *(f"- {r}" for r in decision.reasons)]
    return "\n".join(lines)


def format_run_json(run: Run) -> str:
    """Render a run's metadata and results as JSON: ``{"info": ..., "results": [...]}``.

    Args:
        run (Run): From :func:`~probelauf.project.store.load_run`.

    Returns:
        str: Indented JSON.
    """
    return _RunJson(info=run.info, results=run.results).model_dump_json(indent=2)


def format_attempts_json(attempts: list[tuple[Result, Transcript | None]]) -> str:
    """Render attempts with their transcripts as a JSON list of ``{"result", "transcript"}``.

    Args:
        attempts (list[tuple[Result, Transcript | None]]): Results and their transcripts.

    Returns:
        str: Indented JSON.
    """
    items = [_AttemptJson(result=r, transcript=t) for r, t in attempts]
    return "[\n" + ",\n".join(i.model_dump_json(indent=2) for i in items) + "\n]" if items else "[]"


class _RunJson(Model):
    info: RunInfo
    results: list[Result]


class _AttemptJson(Model):
    result: Result
    transcript: Transcript | None


def _run_summary(info: RunInfo, m: Metrics) -> RunSummary:
    return RunSummary(
        run_id=info.run_id,
        config=info.config.name,
        config_sha256=info.config.sha256,
        benchmark=info.benchmark,
        environment_version=info.environment_version,
        k=info.k,
        metrics=MetricsReport(
            success_rate=m.success_rate,
            pass_k=m.pass_k,
            errors=m.errors,
            results=m.results,
            mean_steps=m.mean_steps,
            mean_duration_s=m.mean_duration_s,
            mean_tokens=m.mean_tokens,
            cost=m.cost,
        ),
    )


def _scenario_report(c: Comparison, s: ScenarioComparison) -> ScenarioReport:
    failed = [
        FailedAttempt(
            run=side,
            repeat=r.repeat,
            status=r.status,
            failed_checks=[x.name for x in r.checks if not x.passed],
            error=r.error,
            error_type=r.error_type,
        )
        for side, run in (("baseline", c.baseline), ("candidate", c.candidate))
        for r in run.results
        if r.scenario_id == s.scenario_id and r.status != "pass"
    ]
    return ScenarioReport(
        id=s.scenario_id,
        cls=s.cls,
        baseline=_outcome(s.baseline),
        candidate=_outcome(s.candidate),
        failed_attempts=failed,
    )


def _outcome(o: Outcome) -> OutcomeReport:
    return OutcomeReport(passed=o.passed, failed=o.failed, errors=o.errors)


def _metric_rows(a: Metrics, b: Metrics) -> list[str]:
    def pct(value: float | None) -> str:
        return "–" if value is None else f"{value:.1%}"

    return [
        f"| success rate | {pct(a.success_rate)} | {pct(b.success_rate)} |",
        f"| pass^k | {pct(a.pass_k)} | {pct(b.pass_k)} |",
        f"| errors | {a.errors} | {b.errors} |",
        *(
            f"| {label} | {number(x, fmt)} | {number(y, fmt)}{change(x, y)} |"
            for label, x, y, fmt in cost_rows(a, b)
        ),
    ]


def _counts(o: Outcome) -> str:
    text = f"{o.passed}/{o.valid} pass"
    return text + (f", {o.errors} error(s)" if o.errors else "")


def _failed_checks(results: list[Result], scenario_id: str) -> list[str]:
    """Names of the checks that failed in any repeat, sorted."""
    return sorted(
        {c.name for r in results if r.scenario_id == scenario_id for c in r.checks if not c.passed}
    )
