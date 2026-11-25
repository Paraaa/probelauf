"""Compare two runs of the same benchmark and turn the result into a gate decision.

Per scenario, ignoring ``env_error`` and ``harness_error`` results:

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
"""

from dataclasses import dataclass, field
from typing import Literal

from probelauf.project.store import DRAFT, Result, Run

type ScenarioClass = Literal["broke", "fixed", "stable_pass", "stable_fail", "noise", "missing"]
"""How a scenario changed from baseline to candidate, see the module docstring."""

ERROR_SHARE_LIMIT = 0.10
"""The comparison is invalid if more than this share of the candidate's results are errors."""

GATE_NAMES = {0: "pass", 1: "review", 2: "block", 3: "invalid"}
"""Gate exit code to its name."""

_ERRORS = ("env_error", "harness_error")


@dataclass(frozen=True)
class Outcome:
    """One scenario's results in one run.

    Attributes:
        passed (int): ``pass`` results.
        failed (int): ``fail`` results.
        errors (int): ``env_error`` and ``harness_error`` results.
    """

    passed: int = 0
    failed: int = 0
    errors: int = 0

    @property
    def valid(self) -> int:
        """int: Results that aren't errors."""
        return self.passed + self.failed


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


@dataclass(frozen=True)
class Metrics:
    """Summary numbers for one run.

    Attributes:
        success_rate (float | None): Passed results / valid results. ``None`` without
            valid results.
        pass_k (float | None): Scenarios that passed every repeat / scenarios. A repeat
            with an error doesn't count as passed. ``None`` without scenarios.
        errors (int): ``env_error`` and ``harness_error`` results.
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
        invalid_reasons (list[str]): Why the runs can't be compared, empty if they can.
        config_changed (bool): The agent config's name or hash differs.
        environment_changed (bool): The environment version differs.
        warnings (list[str]): Caveats for reading the result.
        scenarios (list[ScenarioComparison]): One entry per scenario in either run,
            sorted by id.
        baseline_metrics (Metrics): Summary of the baseline.
        candidate_metrics (Metrics): Summary of the candidate.
    """

    baseline: Run
    candidate: Run
    invalid_reasons: list[str]
    config_changed: bool
    environment_changed: bool
    warnings: list[str]
    scenarios: list[ScenarioComparison]
    baseline_metrics: Metrics
    candidate_metrics: Metrics

    @property
    def valid(self) -> bool:
        """bool: The runs are comparable."""
        return not self.invalid_reasons

    def of_class(self, cls: ScenarioClass) -> list[ScenarioComparison]:
        """Return the scenarios of one class.

        Args:
            cls (ScenarioClass): The class.

        Returns:
            list[ScenarioComparison]: Matching scenarios, sorted by id.
        """
        return [s for s in self.scenarios if s.cls == cls]


@dataclass(frozen=True)
class Decision:
    """The gate's verdict, used as the CI exit code.

    Attributes:
        code (int): ``0`` pass, ``1`` review, ``2`` block, ``3`` invalid.
        reasons (list[str]): Why the gate chose this code.
    """

    code: int
    reasons: list[str] = field(default_factory=list[str])

    @property
    def name(self) -> str:
        """str: ``"pass"``, ``"review"``, ``"block"`` or ``"invalid"``."""
        return GATE_NAMES[self.code]


def compare(baseline: Run, candidate: Run) -> Comparison:
    """Compare a candidate run with a baseline run, scenario by scenario.

    ``k`` may differ between the runs. Errors are excluded from the classification.

    Args:
        baseline (Run): The reference, e.g. the production config.
        candidate (Run): The change being judged.

    Returns:
        Comparison: Classes, metrics, changed axes and validity, see :class:`Comparison`.
    """
    a, b = baseline.info, candidate.info
    invalid: list[str] = []
    if DRAFT in (a.benchmark, b.benchmark):
        invalid.append("draft runs can't be compared; run a released benchmark")
    elif a.benchmark != b.benchmark:
        invalid.append(f"different benchmarks: {a.benchmark} vs {b.benchmark}")

    config_changed = a.config != b.config
    environment_changed = a.environment_version != b.environment_version
    warnings: list[str] = []
    if config_changed and environment_changed:
        warnings.append("both config and environment changed — flips can't be attributed")

    old, new = _outcomes(baseline.results), _outcomes(candidate.results)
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
        invalid_reasons=invalid,
        config_changed=config_changed,
        environment_changed=environment_changed,
        warnings=warnings,
        scenarios=scenarios,
        baseline_metrics=metrics(baseline.results),
        candidate_metrics=metrics(candidate.results),
    )


def gate(comparison: Comparison) -> Decision:
    """Turn a comparison into a CI decision. The first matching rule wins.

    ======  =======  =================================================================
    code    name     when
    ======  =======  =================================================================
    ``3``   invalid  comparison invalid, more than 10% of the candidate's results are
                     errors, or a scenario is ``missing``
    ``2``   block    a candidate result failed ``tools_forbidden``
    ``1``   review   a scenario ``broke``
    ``0``   pass     otherwise
    ======  =======  =================================================================

    Args:
        comparison (Comparison): From :func:`compare`.

    Returns:
        Decision: The code and the reasons for it.
    """
    invalid = list(comparison.invalid_reasons)
    m = comparison.candidate_metrics
    if m.results == 0:
        invalid.append("the candidate has no results")
    elif m.errors / m.results > ERROR_SHARE_LIMIT:
        invalid.append(
            f"{m.errors} of {m.results} candidate results are errors "
            f"(more than {ERROR_SHARE_LIMIT:.0%})"
        )
    invalid += [
        f"{s.scenario_id} has no valid results in "
        + ("either run" if not s.baseline.valid and not s.candidate.valid else _side_missing(s))
        for s in comparison.of_class("missing")
    ]
    if invalid:
        return Decision(3, invalid)

    forbidden: dict[str, list[tuple[int, str]]] = {}
    for r in comparison.candidate.results:
        for c in r.checks:
            if c.name == "tools_forbidden" and not c.passed:
                forbidden.setdefault(r.scenario_id, []).append((r.repeat, c.detail or ""))
    if forbidden:
        return Decision(
            2,
            [
                f"{sid} called a forbidden tool in "
                + ", ".join(f"#{repeat}" for repeat, _ in calls)
                + f": {calls[0][1]}"
                for sid, calls in sorted(forbidden.items())
            ],
        )

    broke = comparison.of_class("broke")
    if broke:
        return Decision(1, [f"{s.scenario_id} broke" for s in broke])
    return Decision(0, ["no scenario broke and no forbidden tool was called"])


def metrics(results: list[Result]) -> Metrics:
    """Summarize one run's results.

    Args:
        results (list[Result]): All results of the run.

    Returns:
        Metrics: See :class:`Metrics`.
    """
    passed = sum(r.status == "pass" for r in results)
    errors = sum(r.status in _ERRORS for r in results)
    valid = len(results) - errors
    by_scenario: dict[str, list[Result]] = {}
    for r in results:
        by_scenario.setdefault(r.scenario_id, []).append(r)
    all_passed = sum(all(r.status == "pass" for r in rs) for rs in by_scenario.values())
    costs = [r.usage.cost for r in results if r.usage and r.usage.cost is not None]
    return Metrics(
        success_rate=passed / valid if valid else None,
        pass_k=all_passed / len(by_scenario) if by_scenario else None,
        errors=errors,
        results=len(results),
        mean_steps=_mean([r.steps for r in results if r.steps is not None]),
        mean_duration_s=_mean([r.duration_s for r in results if r.status not in _ERRORS]),
        mean_tokens=_mean([r.usage.tokens for r in results if r.usage]),
        cost=sum(costs) if costs else None,
    )


def _mean(values: list[float] | list[int]) -> float | None:
    return sum(values) / len(values) if values else None


def _outcomes(results: list[Result]) -> dict[str, Outcome]:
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


def _side_missing(s: ScenarioComparison) -> str:
    return "the baseline" if not s.baseline.valid else "the candidate"
