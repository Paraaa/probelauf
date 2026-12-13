"""Output models for runs: a comparison, one run, a list of runs and single attempts.

Each model is what one command prints: ``-f json`` dumps it, the terminal renders it. The
JSON schema of :class:`CompareReport` is published as ``docs/public/schema/compare-report.json``
and checked against the model by a test.
"""

from collections import Counter
from typing import Literal

from pydantic import ConfigDict, Field

from probelauf._model import Model
from probelauf.comparing.compare import (
    Comparison,
    Metrics,
    Outcome,
    ScenarioClass,
    ScenarioComparison,
    metrics,
    outcomes,
)
from probelauf.comparing.constants import COMPARE_REPORT_VERSION
from probelauf.comparing.exceptions import CompareError
from probelauf.core.split import Split
from probelauf.project.store import Result, Run, RunInfo, Status, Transcript
from probelauf.running.grade import diff_snapshots

type RunState = Literal["complete", "interrupted", "unfinished"]
"""Whether a run finished, was stopped with Ctrl-C, or is still running or crashed."""


class MetricsReport(Model):
    """Summary numbers of one run, see :class:`~probelauf.comparing.compare.Metrics`.

    Attributes:
        success_rate (float | None): Passed results / valid results.
        pass_k (float | None): Scenarios that passed every repeat / scenarios.
        errors (int): ``error`` results.
        error_types (dict[str, int]): Errors by type, e.g. ``{"AgentError": 2}``, most
            frequent first; results without a recorded type count as ``unknown``.
        results (int): All results.
        mean_steps (float | None): Tool calls per attempt.
        mean_duration_s (float | None): Wall time per attempt in seconds.
        mean_tokens (float | None): Input plus output tokens per attempt.
        cost (float | None): Total cost.
    """

    success_rate: float | None
    pass_k: float | None
    errors: int
    error_types: dict[str, int] = {}
    results: int
    mean_steps: float | None = None
    mean_duration_s: float | None = None
    mean_tokens: float | None = None
    cost: float | None = None


class RunSummary(Model):
    """A run's identity and summary numbers.

    Attributes:
        run_id (str): The run id.
        config (str): Agent config name.
        config_sha256 (str): Agent config hash.
        benchmark (str): Benchmark name, or ``draft``.
        split (Split | None): The scenario set the run was limited to, if any.
        environment_version (str): Environment version.
        k (int): Repeats per scenario.
        state (RunState): Whether the run finished.
        metrics (MetricsReport): The run's summary numbers.
    """

    run_id: str
    config: str
    config_sha256: str
    benchmark: str
    split: Split | None = None
    environment_version: str
    k: int
    state: RunState = "complete"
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


class FailedCheck(Model):
    """A check that didn't pass.

    Attributes:
        name (str): The check, e.g. ``answer_facts`` or ``end_state[0]``.
        detail (str | None): Why it failed.
    """

    name: str
    detail: str | None = None


class FailedAttempt(Model):
    """One repeat that didn't pass.

    Attributes:
        run (str): ``baseline`` or ``candidate``.
        repeat (int): 1-based repeat number.
        status (str): ``fail`` or ``error``.
        failed_checks (list[FailedCheck]): The checks that failed, with their details.
        error (str | None): The error message, for errors.
        error_type (str | None): The error's type, e.g. ``AgentError``, if it was recorded.
    """

    run: str
    repeat: int
    status: str
    failed_checks: list[FailedCheck]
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
    """A comparison, as ``probelauf compare`` prints it.

    Attributes:
        version (int): :data:`~probelauf.comparing.constants.COMPARE_REPORT_VERSION`.
        baseline (RunSummary): The reference run.
        candidate (RunSummary): The run being judged.
        benchmark (str): The benchmark both ran on.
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
    benchmark: str
    config_changed: bool
    environment_changed: bool
    warnings: list[str]
    forbidden_calls: list[ForbiddenCallReport]
    scenarios: list[ScenarioReport]

    def of_class(self, cls: ScenarioClass) -> list[ScenarioReport]:
        """Return the scenarios of one class.

        Args:
            cls (ScenarioClass): The class.

        Returns:
            list[ScenarioReport]: Matching scenarios, by id.
        """
        return [s for s in self.scenarios if s.cls == cls]


class ScenarioStatuses(Model):
    """One scenario's attempts in a run.

    Attributes:
        id (str): The scenario id.
        statuses (list[Status]): Status of each repeat, in order.
        failed_checks (list[str]): Names of the checks that failed in any repeat, sorted.
    """

    id: str
    statuses: list[Status]
    failed_checks: list[str] = []


class RunReport(Model):
    """One run, as ``probelauf run`` and ``probelauf show RUN`` print it.

    Attributes:
        summary (RunSummary): Identity and summary numbers.
        info (RunInfo): The run's full metadata, as in ``run.json``.
        scenarios (list[ScenarioStatuses]): Statuses per scenario, in run order.
        results (list[Result]): Every result.
    """

    summary: RunSummary
    info: RunInfo
    scenarios: list[ScenarioStatuses]
    results: list[Result]


class RunList(Model):
    """Runs, as ``probelauf runs`` prints them.

    Attributes:
        runs (list[RunSummary]): The runs, oldest first.
    """

    runs: list[RunSummary]


class TableColumn(Model):
    """One column of :class:`RunTable`: an agent config, over one or more runs.

    Attributes:
        label (str): The heading: the config name of the newest run, with ``@`` and the
            short hash if another column has the same name.
        configs (list[str]): Every name the config ran under, e.g. an optimization round's
            candidate and the config it was saved as.
        config_sha256 (str): Agent config hash; it identifies the column.
        run_ids (list[str]): The runs pooled in this column, in the order given.
        environment_versions (list[str]): Their environment versions, each once.
        metrics (MetricsReport): Summary numbers over all their results.
    """

    label: str
    configs: list[str]
    config_sha256: str
    run_ids: list[str]
    environment_versions: list[str]
    metrics: MetricsReport


class TableRow(Model):
    """One scenario of :class:`RunTable`.

    Attributes:
        id (str): The scenario id.
        split (Split | None): The scenario set, if a run limited to one set covered it.
        cells (list[OutcomeReport | None]): Results per column, in column order; ``None``
            where no run of the column covered the scenario.
    """

    id: str
    split: Split | None = None
    cells: list[OutcomeReport | None]


class RunTable(Model):
    """Several runs side by side, one column per config, as ``probelauf table`` prints them.

    Attributes:
        benchmark (str): The benchmark all runs are on.
        columns (list[TableColumn]): One per config, in the order of their first run.
        scenarios (list[TableRow]): One per scenario in any run, by id.
        warnings (list[str]): Caveats for reading the table.
    """

    benchmark: str
    columns: list[TableColumn]
    scenarios: list[TableRow]
    warnings: list[str] = []


class AttemptReport(Model):
    """One attempt in detail.

    Attributes:
        result (Result): The graded result.
        transcript (Transcript | None): Everything that happened, ``None`` if it's missing.
        state_diff (list[str] | None): The changes from the snapshot before the turn to the
            one after, one line each, see :func:`~probelauf.running.grade.diff_snapshots`;
            ``None`` without both snapshots.
    """

    result: Result
    transcript: Transcript | None
    state_diff: list[str] | None = None


class AttemptsReport(Model):
    """Attempts of a run, as ``probelauf show RUN SCENARIO`` prints them.

    Attributes:
        run_id (str): The run.
        attempts (list[AttemptReport]): The matching attempts, in run order.
    """

    run_id: str
    attempts: list[AttemptReport]


def compare_report(comparison: Comparison) -> CompareReport:
    """Build the report of a comparison.

    Args:
        comparison (Comparison): From :func:`~probelauf.comparing.compare.compare`.

    Returns:
        CompareReport: The report; ``model_dump_json(by_alias=True)`` gives the JSON.
    """
    c = comparison
    return CompareReport(
        baseline=_summary(c.baseline, c.baseline_metrics),
        candidate=_summary(c.candidate, c.candidate_metrics),
        benchmark=c.baseline.info.benchmark,
        config_changed=c.config_changed,
        environment_changed=c.environment_changed,
        warnings=c.warnings,
        forbidden_calls=[
            ForbiddenCallReport(scenario_id=f.scenario_id, repeat=f.repeat, detail=f.detail)
            for f in c.forbidden_calls
        ],
        scenarios=[_scenario_report(c, s) for s in c.scenarios],
    )


def run_report(run: Run) -> RunReport:
    """Build the report of one run.

    Args:
        run (Run): From :func:`~probelauf.project.store.load_run`.

    Returns:
        RunReport: Summary, metadata, statuses per scenario and every result.
    """
    by_scenario: dict[str, list[Result]] = {}
    for r in run.results:
        by_scenario.setdefault(r.scenario_id, []).append(r)
    return RunReport(
        summary=_summary(run, metrics(run.results)),
        info=run.info,
        scenarios=[
            ScenarioStatuses(
                id=sid,
                statuses=[r.status for r in results],
                failed_checks=sorted({c.name for r in results for c in r.checks if not c.passed}),
            )
            for sid, results in by_scenario.items()
        ],
        results=run.results,
    )


def run_list(runs: list[Run]) -> RunList:
    """Build the list of runs.

    Args:
        runs (list[Run]): The runs, in the order to show them.

    Returns:
        RunList: One summary per run.
    """
    return RunList(runs=[_summary(r, metrics(r.results)) for r in runs])


def run_table(runs: list[Run]) -> RunTable:
    """Put runs side by side: one column per agent config, one row per scenario.

    Runs of the same config share a column, and their results are pooled, e.g. a config's
    run on the training set and its run on the test set. The same config is the same hash:
    an optimization's candidate and the config it was saved as share a column too. Unlike
    :func:`~probelauf.comparing.compare.compare`, nothing is classified.

    Args:
        runs (list[Run]): At least one run, all on the same benchmark.

    Returns:
        RunTable: The columns with their metrics, and per scenario the results per column.

    Raises:
        CompareError: No run is given, or the runs are on different benchmarks.
    """
    if not runs:
        raise CompareError("no runs to show")
    benchmarks = sorted({r.info.benchmark for r in runs})
    if len(benchmarks) > 1:
        raise CompareError(f"different benchmarks: {', '.join(benchmarks)}")
    groups: dict[str, list[Run]] = {}
    for r in runs:
        groups.setdefault(r.info.config.sha256, []).append(r)
    newest = {
        sha: max(group, key=lambda r: (r.info.started_at, r.info.run_id)).info.config.name
        for sha, group in groups.items()
    }
    names = Counter(newest.values())
    columns: list[TableColumn] = []
    per_column: list[dict[str, Outcome]] = []
    for sha, group in groups.items():
        results = [x for r in group for x in r.results]
        envs = list(dict.fromkeys(r.info.environment_version for r in group))
        name = newest[sha]
        columns.append(
            TableColumn(
                label=f"{name}@{sha[:7]}" if names[name] > 1 else name,
                configs=list(dict.fromkeys(r.info.config.name for r in group)),
                config_sha256=sha,
                run_ids=[r.info.run_id for r in group],
                environment_versions=envs,
                metrics=_metrics_report(results, metrics(results)),
            )
        )
        per_column.append(outcomes(results))
    splits: dict[str, Split] = {}
    for r in runs:
        if r.info.split is not None:
            for x in r.results:
                splits.setdefault(x.scenario_id, r.info.split)
    ids = sorted({sid for o in per_column for sid in o})
    warnings: list[str] = []
    if len({e for c in columns for e in c.environment_versions}) > 1:
        warnings.append("the runs used different environment versions")
    return RunTable(
        benchmark=benchmarks[0],
        columns=columns,
        scenarios=[
            TableRow(
                id=sid,
                split=splits.get(sid),
                cells=[_outcome(o[sid]) if sid in o else None for o in per_column],
            )
            for sid in ids
        ],
        warnings=warnings,
    )


def attempts_report(
    run_id: str, attempts: list[tuple[Result, Transcript | None]]
) -> AttemptsReport:
    """Build the report of single attempts.

    Args:
        run_id (str): The run they belong to.
        attempts (list[tuple[Result, Transcript | None]]): Results and their transcripts.

    Returns:
        AttemptsReport: The attempts, each with its state diff.
    """
    return AttemptsReport(
        run_id=run_id,
        attempts=[
            AttemptReport(
                result=result,
                transcript=transcript,
                state_diff=(
                    diff_snapshots(transcript.snapshot_before, transcript.snapshot_after)
                    if transcript is not None
                    and transcript.snapshot_before is not None
                    and transcript.snapshot_after is not None
                    else None
                ),
            )
            for result, transcript in attempts
        ],
    )


def run_state(info: RunInfo) -> RunState:
    """Tell whether a run finished.

    Args:
        info (RunInfo): The run's metadata.

    Returns:
        RunState: ``complete``, ``interrupted`` (Ctrl-C) or ``unfinished``.
    """
    return "complete" if info.complete else ("interrupted" if info.interrupted else "unfinished")


def _summary(run: Run, m: Metrics) -> RunSummary:
    info = run.info
    return RunSummary(
        run_id=info.run_id,
        config=info.config.name,
        config_sha256=info.config.sha256,
        benchmark=info.benchmark,
        split=info.split,
        environment_version=info.environment_version,
        k=info.k,
        state=run_state(info),
        metrics=_metrics_report(run.results, m),
    )


def _metrics_report(results: list[Result], m: Metrics) -> MetricsReport:
    counts = Counter(r.error_type or "unknown" for r in results if r.error is not None)
    return MetricsReport(
        success_rate=m.success_rate,
        pass_k=m.pass_k,
        errors=m.errors,
        error_types=dict(sorted(counts.items(), key=lambda x: (-x[1], x[0]))),
        results=m.results,
        mean_steps=m.mean_steps,
        mean_duration_s=m.mean_duration_s,
        mean_tokens=m.mean_tokens,
        cost=m.cost,
    )


def _scenario_report(c: Comparison, s: ScenarioComparison) -> ScenarioReport:
    failed = [
        FailedAttempt(
            run=side,
            repeat=r.repeat,
            status=r.status,
            failed_checks=[
                FailedCheck(name=x.name, detail=x.detail) for x in r.checks if not x.passed
            ],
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
