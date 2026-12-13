"""The optimization loop: propose prompts, measure them on the training set, judge on the test set.

Per optimization::

    baseline on train
    round 1..n:  optimizer.propose(best) → candidate on train → kept if it passes more
                 and breaks no scenario
    if a candidate was kept:  baseline and best on test, compared
                              → configs/<out>.yaml, for a person to adopt

Everything is recorded in ``.probelauf/optimizations/<id>/``: each round's config and
``report.json``. The runs are in ``.probelauf/runs/``, marked with their scenario set.
"""

import secrets
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field

from probelauf._model import Model
from probelauf.comparing.compare import compare
from probelauf.comparing.constants import ERROR_SHARE_LIMIT
from probelauf.comparing.reports import CompareReport, RunSummary, compare_report, run_report
from probelauf.exceptions import LlmError
from probelauf.optimizing.constants import REPORT_FILE, ROUND_CONFIG
from probelauf.optimizing.evaluate import Evaluation, Evaluator
from probelauf.optimizing.events import (
    EvaluationStarted,
    OptimizationStarted,
    OptimizeEvent,
    OptimizeListener,
    Proposing,
    RoundFinished,
)
from probelauf.optimizing.exceptions import OptimizeError, ProposalError
from probelauf.optimizing.optimizer import Optimizer, RoundResult
from probelauf.optimizing.prompts import Prompts
from probelauf.project.config import AgentConfig, Project, dump_agent_config
from probelauf.project.constants import NAME_PATTERN
from probelauf.running.extract import FactExtractor


class RoundReport(Model):
    """One round of an optimization.

    Attributes:
        round (int): 1-based round number.
        accepted (bool): The candidate became the new best.
        reason (str): Why it was kept or not.
        analysis (str | None): What the optimizer said about its proposal.
        run_id (str | None): The candidate's run on the training set, ``None`` if it
            didn't run.
        success_rate (float | None): Its success rate on the training set.
        pass_k (float | None): Its pass^k on the training set.
        config_file (str | None): The candidate config, relative to the project folder.
    """

    round: int
    accepted: bool
    reason: str
    analysis: str | None = None
    run_id: str | None = None
    success_rate: float | None = None
    pass_k: float | None = None
    config_file: str | None = None


class OptimizationReport(Model):
    """An optimization, as ``probelauf optimize`` prints it and ``report.json`` stores it.

    Attributes:
        optimization_id (str): ``YYYYMMDD-HHMMSS-<config>-<4 hex>``, UTC; also the folder.
        config (str): The config it started from.
        benchmark (str): The benchmark.
        optimizer (str): What proposed the candidates, e.g. a model name.
        k (int): Repeats per scenario.
        test_share (float): Expected share of the test set.
        train_scenarios (list[str]): Scenarios in the training set.
        test_scenarios (list[str]): Scenarios in the test set.
        baseline (RunSummary): The starting config on the training set.
        rounds (list[RoundReport]): Every round, in order.
        best_round (int | None): The round of the best candidate, ``None`` if none was kept.
        prompts (Prompts | None): The best candidate's prompts.
        test (CompareReport | None): The starting config against the best candidate on the
            test set. ``None`` if no candidate was kept.
        proposed_config (str | None): The best candidate's config, relative to the project
            folder, for a person to adopt.
        warnings (list[str]): Caveats for reading the result.
        interrupted (bool): The optimization was stopped early, e.g. by Ctrl-C.
    """

    optimization_id: str
    config: str
    benchmark: str
    optimizer: str
    k: int = Field(ge=1)
    test_share: float
    train_scenarios: list[str]
    test_scenarios: list[str]
    baseline: RunSummary | None = None
    rounds: list[RoundReport] = []
    best_round: int | None = None
    prompts: Prompts | None = None
    test: CompareReport | None = None
    proposed_config: str | None = None
    warnings: list[str] = []
    interrupted: bool = False


def optimize(
    project: Project,
    config_name: str,
    benchmark: str,
    optimizer: Optimizer,
    *,
    rounds: int | None = None,
    k: int | None = None,
    out: str | None = None,
    extractor: FactExtractor | None = None,
    on_event: OptimizeListener | None = None,
) -> OptimizationReport:
    """Optimize a config's prompts against a benchmark's training set.

    A candidate is kept if it passes a larger share of the training set than the best so
    far, breaks no scenario that passed every repeat, and has few errors. If one was kept,
    the best candidate and the starting config run on the test set, which the optimizer
    never sees, and the best is written to ``configs/<out>.yaml``. Nothing else in the
    project changes. A round whose proposal is unusable, or whose optimizer model fails, is
    skipped. Ctrl-C ends the optimization early with a report of what was done.

    Args:
        project (Project): From :func:`~probelauf.project.config.load_project`.
        config_name (str): The agent config to start from.
        benchmark (str): A released benchmark.
        optimizer (Optimizer): Proposes the candidates.
        rounds (int | None): Candidates to try, defaults to ``[optimize] rounds``.
        k (int | None): Repeats per scenario, defaults to the project's ``k``.
        out (str | None): Name of the proposed config, defaults to ``<config>-optimized``.
        extractor (FactExtractor | None): Fact extractor for ``answer_facts``.
        on_event (OptimizeListener | None): Receives the progress, see
            :mod:`~probelauf.optimizing.events`.

    Returns:
        OptimizationReport: What was tried and how the best did on the test set.

    Raises:
        OptimizeError: ``out`` is invalid or exists, a scenario set is empty, or the
            config's prompts can't be read.
        ConfigError: A config or an adapter factory is invalid.
        StoreError: The benchmark doesn't exist or doesn't match its scenarios.
        SetupError: The environment setup failed.
    """
    emit = on_event or _ignore
    out = out or f"{config_name}-optimized"
    target = _target(project, out)
    evaluator = Evaluator(project, config_name, benchmark, k=k, extractor=extractor, on_event=emit)
    train, test = evaluator.scenarios("train"), evaluator.scenarios("test")
    for split, scenarios in (("training", train), ("test", test)):
        if not scenarios:
            raise OptimizeError(
                f"benchmark {benchmark!r} has no scenarios in the {split} set; change "
                f"`test_share` (now {project.optimize.test_share}) under [optimize] in "
                "probelauf.toml"
            )
    started = datetime.now(UTC)
    optimization_id = f"{started:%Y%m%d-%H%M%S}-{config_name}-{secrets.token_hex(2)}"
    folder = project.optimizations_dir / optimization_id
    report = OptimizationReport(
        optimization_id=optimization_id,
        config=config_name,
        benchmark=benchmark,
        optimizer=optimizer.name,
        k=evaluator.k,
        test_share=project.optimize.test_share,
        train_scenarios=[s.id for s in train],
        test_scenarios=[s.id for s in test],
    )
    loop = _Loop(project, evaluator, optimizer, folder, out, emit)
    try:
        with evaluator:
            emit(
                OptimizationStarted(
                    optimization_id,
                    config_name,
                    benchmark,
                    len(train),
                    len(test),
                    rounds or project.optimize.rounds,
                    evaluator.k,
                )
            )
            report = loop.run(report, rounds or project.optimize.rounds, target)
    except KeyboardInterrupt:
        report = loop.report(report).model_copy(update={"interrupted": True})
    _write(folder / REPORT_FILE, report.model_dump_json(indent=2))
    return report


class _Loop:
    """The state of one optimization while it runs, so an interruption can still report."""

    def __init__(
        self,
        project: Project,
        evaluator: Evaluator,
        optimizer: Optimizer,
        folder: Path,
        out: str,
        emit: OptimizeListener,
    ) -> None:
        self.project, self.evaluator, self.optimizer = project, evaluator, optimizer
        self.folder, self.out, self.emit = folder, out, emit
        self.baseline: Evaluation | None = None
        self.best: Evaluation | None = None
        self.best_round: int | None = None
        self.history: list[RoundResult] = []
        self.rounds: list[RoundReport] = []

    def run(self, report: OptimizationReport, rounds: int, target: Path) -> OptimizationReport:
        """Measure the baseline, run the rounds, and judge the best on the test set."""
        ev = self.evaluator
        self.emit(EvaluationStarted("baseline", "train"))
        self.baseline = self.best = ev.evaluate_config(ev.config, "train", ev.prompts)
        for n in range(1, rounds + 1):
            self._round(n)
        report = self.report(report)
        if self.best_round is None or self.best is None:
            return report
        final = AgentConfig.from_data(self.out, self.best.config.data)
        self.emit(EvaluationStarted("baseline", "test"))
        before = ev.evaluate_config(ev.config, "test", ev.prompts)
        self.emit(EvaluationStarted(self.out, "test"))
        after = ev.evaluate_config(final, "test", self.best.prompts)
        comparison = compare_report(compare(before.run, after.run))
        header = (
            f"# Proposed by `probelauf optimize` ({report.optimization_id}) from "
            f"{report.config}, round {self.best_round}.\n# Check the report before adopting it.\n"
        )
        _write(target, header + dump_agent_config(final.data))
        warnings = list(report.warnings)
        old, new = before.success_rate, after.success_rate
        if old is not None and new is not None and new < old:
            warnings.append(
                f"the candidate passes less of the test set ({old:.0%} → {new:.0%}): it "
                "probably fits the training set only"
            )
        return report.model_copy(
            update={
                "test": comparison,
                "proposed_config": str(target.relative_to(self.project.root.parent)),
                "warnings": warnings,
            }
        )

    def report(self, report: OptimizationReport) -> OptimizationReport:
        """The report with everything done so far."""
        best = self.best if self.best_round is not None else None
        return report.model_copy(
            update={
                "baseline": _summary(self.baseline),
                "rounds": list(self.rounds),
                "best_round": self.best_round,
                "prompts": best.prompts if best else None,
            }
        )

    def _round(self, n: int) -> None:
        if self.best is None:
            raise RuntimeError("the baseline must run before the rounds")
        best_rate = self.best.success_rate
        self.emit(Proposing(n))
        try:
            proposal = self.optimizer.propose(self.best, list(self.history), self.evaluator.tools)
            config = self.evaluator.config_for(proposal.prompts, f"{self.out}-r{n}")
        except ProposalError as e:
            self._finish(RoundReport(round=n, accepted=False, reason=f"unusable: {e}"), best_rate)
            return
        except LlmError as e:
            reason = f"the optimizer failed: {e}"
            self._finish(RoundReport(round=n, accepted=False, reason=reason), best_rate)
            return
        if config.data == self.best.config.data:
            self._finish(
                RoundReport(
                    round=n,
                    accepted=False,
                    reason="no change to the best prompts",
                    analysis=proposal.analysis,
                ),
                best_rate,
                proposal.prompts,
            )
            return
        file = self.folder / ROUND_CONFIG.format(round=n)
        _write(file, dump_agent_config(config.data))
        self.emit(EvaluationStarted(f"round {n}", "train"))
        candidate = self.evaluator.evaluate_config(config, "train", proposal.prompts)
        accepted, reason = judge(self.best, candidate)
        self._finish(
            RoundReport(
                round=n,
                accepted=accepted,
                reason=reason,
                analysis=proposal.analysis,
                run_id=candidate.run.info.run_id,
                success_rate=candidate.metrics.success_rate,
                pass_k=candidate.metrics.pass_k,
                config_file=str(file.relative_to(self.project.root.parent)),
            ),
            best_rate,
            proposal.prompts,
        )
        if accepted:
            self.best, self.best_round = candidate, n

    def _finish(
        self, r: RoundReport, best_rate: float | None, prompts: Prompts | None = None
    ) -> None:
        self.rounds.append(r)
        self.history.append(
            RoundResult(
                round=r.round,
                prompts=prompts,
                analysis=r.analysis,
                success_rate=r.success_rate,
                accepted=r.accepted,
                reason=r.reason,
            )
        )
        self.emit(RoundFinished(r.round, r.accepted, r.reason, r.success_rate, best_rate))


def judge(best: Evaluation, candidate: Evaluation) -> tuple[bool, str]:
    """Decide whether a candidate replaces the best prompts so far.

    Kept if it has at most :data:`~probelauf.comparing.constants.ERROR_SHARE_LIMIT` errors,
    breaks no scenario (all repeats passed before, all fail now), and passes a larger share
    of its attempts.

    Args:
        best (Evaluation): The best so far, on the training set.
        candidate (Evaluation): The candidate, on the same set.

    Returns:
        tuple[bool, str]: Whether it's kept, and why.
    """
    m = candidate.metrics
    if m.results and m.errors / m.results > ERROR_SHARE_LIMIT:
        return False, f"{m.errors} of {m.results} attempts are errors"
    old, new = best.success_rate, m.success_rate
    if new is None:
        return False, "no valid attempts"
    broke = compare(best.run, candidate.run).of_class("broke")
    if broke:
        return False, f"breaks {', '.join(s.scenario_id for s in broke)}"
    if old is None or new > old:
        before = "–" if old is None else f"{old:.0%}"
        return True, f"passes more: {before} → {new:.0%}"
    return False, f"passes no more: {old:.0%} → {new:.0%}"


def _target(project: Project, out: str) -> Path:
    """The proposed config's path; it must not exist yet."""
    if not NAME_PATTERN.fullmatch(out):
        raise OptimizeError(f"invalid config name {out!r}")
    for suffix in (".yaml", ".yml"):
        if (project.configs_dir / f"{out}{suffix}").exists():
            raise OptimizeError(
                f"config {out!r} already exists in {project.configs_dir}; choose another "
                "name with --out"
            )
    return project.configs_dir / f"{out}.yaml"


def _summary(evaluation: Evaluation | None) -> RunSummary | None:
    return run_report(evaluation.run).summary if evaluation is not None else None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def _ignore(event: OptimizeEvent) -> None:
    """Drop an event; the listener when nobody listens."""
