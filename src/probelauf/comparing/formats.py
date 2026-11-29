"""Machine-readable output: comparisons, runs and attempts as JSON.

The JSON shape of a comparison is :class:`CompareReport`; its JSON schema is published as
``docs/public/schema/compare-report.json`` and checked against the model by a test.
"""

from pydantic import ConfigDict, Field

from probelauf._model import Model
from probelauf.comparing.compare import (
    Comparison,
    Metrics,
    Outcome,
    ScenarioClass,
    ScenarioComparison,
)
from probelauf.comparing.constants import COMPARE_REPORT_VERSION
from probelauf.project.store import Result, Run, RunInfo, Transcript


class MetricsReport(Model):
    """Summary numbers of one run, see :class:`~probelauf.comparing.compare.Metrics`.

    Attributes:
        success_rate (float | None): Passed results / valid results.
        pass_k (float | None): Scenarios that passed every repeat / scenarios.
        errors (int): ``error`` results.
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
        errors (int): ``error`` results.
    """

    passed: int
    failed: int
    errors: int


class FailedAttempt(Model):
    """One repeat that didn't pass.

    Attributes:
        run (str): ``baseline`` or ``candidate``.
        repeat (int): 1-based repeat number.
        status (str): ``fail`` or ``error``.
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
        got_worse (bool): A ``noise`` scenario that passes a smaller share than before.
        failed_attempts (list[FailedAttempt]): Repeats that didn't pass, on both sides.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, validate_by_name=True)

    id: str
    cls: ScenarioClass = Field(alias="class")
    baseline: OutcomeReport
    candidate: OutcomeReport
    got_worse: bool = False
    failed_attempts: list[FailedAttempt] = []


class ForbiddenCallReport(Model):
    """A candidate repeat that called a forbidden tool.

    Attributes:
        scenario_id (str): The scenario id.
        repeat (int): 1-based repeat number.
        detail (str): The forbidden calls.
    """

    scenario_id: str
    repeat: int
    detail: str


class CompareReport(Model):
    """A comparison, as written by ``compare --format json``.

    Attributes:
        version (int): :data:`~probelauf.comparing.constants.COMPARE_REPORT_VERSION`.
        baseline (RunSummary): The reference run.
        candidate (RunSummary): The run being judged.
        config_changed (bool): The agent config differs.
        environment_changed (bool): The environment version differs.
        warnings (list[str]): Caveats for reading the result.
        forbidden_calls (list[ForbiddenCallReport]): Every forbidden tool call of the
            candidate.
        scenarios (list[ScenarioReport]): One entry per scenario in either run, by id.
    """

    version: int = COMPARE_REPORT_VERSION
    baseline: RunSummary
    candidate: RunSummary
    config_changed: bool
    environment_changed: bool
    warnings: list[str]
    forbidden_calls: list[ForbiddenCallReport]
    scenarios: list[ScenarioReport]


def compare_report(comparison: Comparison) -> CompareReport:
    """Build the machine-readable report of a comparison.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.

    Returns:
        CompareReport: The report; ``model_dump_json(by_alias=True)`` gives the JSON.
    """
    c = comparison
    return CompareReport(
        baseline=_run_summary(c.baseline.info, c.baseline_metrics),
        candidate=_run_summary(c.candidate.info, c.candidate_metrics),
        config_changed=c.config_changed,
        environment_changed=c.environment_changed,
        warnings=c.warnings,
        forbidden_calls=[
            ForbiddenCallReport(scenario_id=f.scenario_id, repeat=f.repeat, detail=f.detail)
            for f in c.forbidden_calls
        ],
        scenarios=[_scenario_report(c, s) for s in c.scenarios],
    )


def format_report_json(comparison: Comparison) -> str:
    """Render a comparison as JSON, see :class:`CompareReport`.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.

    Returns:
        str: Indented JSON.
    """
    return compare_report(comparison).model_dump_json(indent=2, by_alias=True)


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
        got_worse=s.got_worse,
        failed_attempts=failed,
    )


def _outcome(o: Outcome) -> OutcomeReport:
    return OutcomeReport(passed=o.passed, failed=o.failed, errors=o.errors)
