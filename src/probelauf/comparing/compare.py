"""Compare two runs of the same benchmark, scenario by scenario.

Per scenario, ignoring ``error`` results:

============  ===========  ============
class         baseline     candidate
============  ===========  ============
broke         all pass     all fail
fixed         all fail     all pass
stable_pass   all pass     all pass
stable_fail   all fail     all fail
noise         any other mix
missing       no valid results on one side
============  ===========  ============

A ``noise`` scenario whose pass share dropped, e.g. 3/3 → 1/3, counts as
:attr:`~ScenarioComparison.got_worse`.
"""

from dataclasses import dataclass
from typing import Literal

from probelauf.comparing.constants import ERROR_SHARE_LIMIT
from probelauf.comparing.exceptions import CompareError
from probelauf.core.split import Split
from probelauf.project.constants import DRAFT
from probelauf.project.store import Result, Run

type ScenarioClass = Literal["broke", "fixed", "stable_pass", "stable_fail", "noise", "missing"]
"""How a scenario changed from baseline to candidate, see the module docstring."""


@dataclass(frozen=True)
class Outcome:
    """One scenario's results in one run.

    Attributes:
        passed (int): ``pass`` results.
        failed (int): ``fail`` results.
        errors (int): ``error`` results.
    """

    passed: int = 0
    failed: int = 0
    errors: int = 0

    @property
    def valid(self) -> int:
        """int: Results that aren't errors."""
        return self.passed + self.failed

    @property
    def pass_share(self) -> float | None:
        """Float | None: Passed results / valid results, ``None`` without valid results."""
        return self.passed / self.valid if self.valid else None


@dataclass(frozen=True)
class ScenarioComparison:
    """One scenario, baseline against candidate.

    Attributes:
        scenario_id (str): The scenario id.
        cls (ScenarioClass): See :data:`ScenarioClass`.
        baseline (Outcome): Results in the baseline run.
        candidate (Outcome): Results in the candidate run.
    """

    scenario_id: str
    cls: ScenarioClass
    baseline: Outcome
    candidate: Outcome

    @property
    def got_worse(self) -> bool:
        """bool: A ``noise`` scenario that passes a smaller share than before, e.g. 3/3 → 1/3."""
        old, new = self.baseline.pass_share, self.candidate.pass_share
        return self.cls == "noise" and old is not None and new is not None and new < old


@dataclass(frozen=True)
class ForbiddenCall:
    """A candidate repeat that called a forbidden tool.

    Attributes:
        scenario_id (str): The scenario id.
        repeat (int): 1-based repeat number.
        detail (str): The failed ``tools_forbidden`` check's detail: the calls.
    """

    scenario_id: str
    repeat: int
    detail: str


@dataclass(frozen=True)
class Metrics:
    """Summary numbers for one run.

    Attributes:
        success_rate (float | None): Passed results / valid results. ``None`` without
            valid results.
        pass_k (float | None): Scenarios that passed every repeat / scenarios. A scenario
            with an ``error`` in any repeat is left out of both, like errors in the success
            rate: whether it passes reliably is unknown. ``None`` without such scenarios.
        errors (int): ``error`` results.
        results (int): All results.
        mean_steps (float | None): Tool calls per attempt, over attempts where the agent
            replied.
        mean_duration_s (float | None): Wall time per attempt in seconds, over valid
            attempts.
        mean_tokens (float | None): Input plus output tokens per attempt, over attempts
            whose agent reported usage.
        cost (float | None): Total cost of the attempts that have one.
    """

    success_rate: float | None
    pass_k: float | None
    errors: int
    results: int
    mean_steps: float | None = None
    mean_duration_s: float | None = None
    mean_tokens: float | None = None
    cost: float | None = None


@dataclass(frozen=True)
class Comparison:
    """The outcome of :func:`compare`.

    Attributes:
        baseline (Run): The reference run.
        candidate (Run): The run being judged.
        config_changed (bool): The agent config's name or hash differs.
        environment_changed (bool): The environment version differs.
        warnings (list[str]): Caveats for reading the result, e.g. too many errors.
        scenarios (list[ScenarioComparison]): One entry per scenario in either run,
            sorted by id.
        baseline_metrics (Metrics): Summary of the baseline.
        candidate_metrics (Metrics): Summary of the candidate.
        forbidden_calls (list[ForbiddenCall]): Every candidate repeat that called a
            forbidden tool, by scenario and repeat.
    """

    baseline: Run
    candidate: Run
    config_changed: bool
    environment_changed: bool
    warnings: list[str]
    scenarios: list[ScenarioComparison]
    baseline_metrics: Metrics
    candidate_metrics: Metrics
    forbidden_calls: list[ForbiddenCall]

    def of_class(self, cls: ScenarioClass) -> list[ScenarioComparison]:
        """Return the scenarios of one class.

        Args:
            cls (ScenarioClass): The class.

        Returns:
            list[ScenarioComparison]: Matching scenarios, sorted by id.
        """
        return [s for s in self.scenarios if s.cls == cls]

    @property
    def got_worse(self) -> list[ScenarioComparison]:
        """list[ScenarioComparison]: The ``noise`` scenarios that got worse, sorted by id."""
        return [s for s in self.scenarios if s.got_worse]


def compare(baseline: Run, candidate: Run) -> Comparison:
    """Compare a candidate run with a baseline run, scenario by scenario.

    ``k`` may differ between the runs. Errors are excluded from the classification. A run
    with more than 10 % errors, or without results, adds a warning.

    Args:
        baseline (Run): The reference, e.g. the production config.
        candidate (Run): The change being judged.

    Returns:
        Comparison: Classes, metrics, changed axes and warnings, see :class:`Comparison`.

    Raises:
        CompareError: A run is a draft run, or the runs are on different benchmarks or
            different scenario sets (training, test, all).
    """
    a, b = baseline.info, candidate.info
    if DRAFT in (a.benchmark, b.benchmark):
        raise CompareError("draft runs can't be compared; run a released benchmark")
    if a.benchmark != b.benchmark:
        raise CompareError(f"different benchmarks: {a.benchmark} vs {b.benchmark}")
    if a.split != b.split:
        raise CompareError(f"different scenario sets: {_set(a.split)} vs {_set(b.split)}")

    config_changed = a.config != b.config
    environment_changed = a.environment_version != b.environment_version
    warnings: list[str] = []
    if config_changed and environment_changed:
        warnings.append("both config and environment changed — flips can't be attributed")
    baseline_metrics, candidate_metrics = metrics(baseline.results), metrics(candidate.results)
    for side, m in (("baseline", baseline_metrics), ("candidate", candidate_metrics)):
        if m.results == 0:
            warnings.append(f"the {side} has no results")
        elif m.errors / m.results > ERROR_SHARE_LIMIT:
            warnings.append(
                f"{m.errors} of {m.results} {side} results are errors "
                f"(more than {ERROR_SHARE_LIMIT:.0%}); the comparison may not hold"
            )

    old, new = outcomes(baseline.results), outcomes(candidate.results)
    scenarios = [
        ScenarioComparison(
            scenario_id=sid,
            cls=_classify(old.get(sid, Outcome()), new.get(sid, Outcome())),
            baseline=old.get(sid, Outcome()),
            candidate=new.get(sid, Outcome()),
        )
        for sid in sorted(set(old) | set(new))
    ]
    return Comparison(
        baseline=baseline,
        candidate=candidate,
        config_changed=config_changed,
        environment_changed=environment_changed,
        warnings=warnings,
        scenarios=scenarios,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        forbidden_calls=[
            ForbiddenCall(r.scenario_id, r.repeat, c.detail or "")
            for r in sorted(candidate.results, key=lambda r: (r.scenario_id, r.repeat))
            for c in r.checks
            if c.name == "tools_forbidden" and not c.passed
        ],
    )


def metrics(results: list[Result]) -> Metrics:
    """Summarize one run's results.

    Args:
        results (list[Result]): All results of the run.

    Returns:
        Metrics: See :class:`Metrics`.
    """
    passed = sum(r.status == "pass" for r in results)
    errors = sum(r.status == "error" for r in results)
    valid = len(results) - errors
    by_scenario: dict[str, list[Result]] = {}
    for r in results:
        by_scenario.setdefault(r.scenario_id, []).append(r)
    complete = [rs for rs in by_scenario.values() if all(r.status != "error" for r in rs)]
    all_passed = sum(all(r.status == "pass" for r in rs) for rs in complete)
    costs = [r.usage.cost for r in results if r.usage and r.usage.cost is not None]
    return Metrics(
        success_rate=passed / valid if valid else None,
        pass_k=all_passed / len(complete) if complete else None,
        errors=errors,
        results=len(results),
        mean_steps=_mean([r.steps for r in results if r.steps is not None]),
        mean_duration_s=_mean([r.duration_s for r in results if r.status != "error"]),
        mean_tokens=_mean([r.usage.tokens for r in results if r.usage]),
        cost=sum(costs) if costs else None,
    )


def _set(split: Split | None) -> str:
    return {"train": "training set", "test": "test set", None: "all scenarios"}[split]


def _mean(values: list[float] | list[int]) -> float | None:
    return sum(values) / len(values) if values else None


def outcomes(results: list[Result]) -> dict[str, Outcome]:
    """Count each scenario's passed, failed and error results.

    Args:
        results (list[Result]): Results of one or more runs.

    Returns:
        dict[str, Outcome]: Scenario id to its :class:`Outcome`.
    """
    counts: dict[str, list[int]] = {}
    for r in results:
        c = counts.setdefault(r.scenario_id, [0, 0, 0])
        c[0 if r.status == "pass" else 1 if r.status == "fail" else 2] += 1
    return {sid: Outcome(*c) for sid, c in counts.items()}


def _classify(baseline: Outcome, candidate: Outcome) -> ScenarioClass:
    if not baseline.valid or not candidate.valid:
        return "missing"
    old_pass, old_fail = baseline.failed == 0, baseline.passed == 0
    new_pass, new_fail = candidate.failed == 0, candidate.passed == 0
    if old_pass and new_fail:
        return "broke"
    if old_fail and new_pass:
        return "fixed"
    if old_pass and new_pass:
        return "stable_pass"
    if old_fail and new_fail:
        return "stable_fail"
    return "noise"
