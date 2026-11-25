"""The drafting pipeline behind ``probelauf draft``.

Per trace: skip it if it has no consent, was processed before or has no feedback; cut it;
draft a scenario (:func:`~probelauf.drafting.draft.draft_scenario`, with ground truth by execution);
run the draft against the policy config; write it with its review file.
"""

import fnmatch
import functools
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from probelauf.core.adapters import AgentUnderTest, DraftingEnvironment
from probelauf.core.scenario import Scenario
from probelauf.drafting.cut import Cut, select_cut
from probelauf.drafting.draft import DraftInputs, DraftModel, draft_scenario
from probelauf.drafting.review import (
    Validation,
    ValidationStatus,
    processed_trace_ids,
    rejection_reasons,
    rejection_reasons_by_trace,
    taken_ids,
    write_draft,
)
from probelauf.drafting.trace import Trace, load_traces
from probelauf.project.config import ConfigError, Project, load_policy_config
from probelauf.running.extract import ExtractionError, Extractor, FactExtractor
from probelauf.running.grade import grade as default_grade
from probelauf.running.run import RunError, run_attempt

type Output = Callable[[str], None]
"""Receives one progress line at a time."""


@dataclass
class DraftRunSummary:
    """What one ``probelauf draft`` run did.

    Every trace read ends up in exactly one bucket: not selected, skipped, drafted or failed.

    Attributes:
        traces_read (int): Traces from the source, including those without consent.
        only (str | None): The ``--only`` glob, if any.
        limit (int | None): The ``--limit``, if any.
        not_selected_only (int): Not matching ``only``.
        not_selected_limit (int): Draftable, but over ``limit``.
        skipped_no_consent (int): Left out because ``consent`` is false.
        skipped_processed (int): Already in a scenario, draft or rejection.
        skipped_no_feedback (int): No feedback, so no cut.
        drafted (list[str]): Ids of the drafts written.
        failed (dict[str, str]): Trace id to the last error, for traces without a draft.
        attempts (int): Drafter model calls in total.
        validation (dict[str, ValidationStatus]): Draft id to its validation status.
    """

    traces_read: int = 0
    only: str | None = None
    limit: int | None = None
    not_selected_only: int = 0
    not_selected_limit: int = 0
    skipped_no_consent: int = 0
    skipped_processed: int = 0
    skipped_no_feedback: int = 0
    drafted: list[str] = field(default_factory=list[str])
    failed: dict[str, str] = field(default_factory=dict[str, str])
    attempts: int = 0
    validation: dict[str, ValidationStatus] = field(default_factory=dict[str, ValidationStatus])

    def lines(self) -> list[str]:
        """Return the summary as printable lines.

        Returns:
            list[str]: One line per number, then one per failed trace.
        """
        passed = sum(1 for s in self.validation.values() if s == "pass")
        reasons: list[str] = []
        if self.only is not None:
            reasons.append(f"{self.not_selected_only} not matching --only {self.only}")
        if self.limit is not None:
            reasons.append(f"{self.not_selected_limit} over --limit {self.limit}")
        not_selected = self.not_selected_only + self.not_selected_limit
        out = [
            f"traces read        {self.traces_read}",
            f"not selected       {not_selected}" + (f" ({', '.join(reasons)})" if reasons else ""),
            f"skipped            {self.skipped_processed} already processed, "
            f"{self.skipped_no_feedback} without feedback, {self.skipped_no_consent} without "
            "consent",
            f"drafts written     {len(self.drafted)} ({passed} pass validation)",
            f"failed             {len(self.failed)}",
            f"drafter calls      {self.attempts}",
        ]
        out += [f"  {trace}: {error}" for trace, error in self.failed.items()]
        return out


def draft_traces(
    project: Project,
    model: DraftModel,
    *,
    only: str | None = None,
    limit: int | None = None,
    extractor: FactExtractor | None = None,
    out: Output = print,
    clock: Callable[[], float] = time.monotonic,
) -> DraftRunSummary:
    """Draft scenarios from the project's traces and write them for review.

    Args:
        project (Project): Needs ``[adapters] traces`` and ``[draft] policy_config``.
        model (DraftModel): The drafter model.
        only (str | None): Glob on trace ids, e.g. ``"c-00*"``.
        limit (int | None): Draft at most this many traces.
        extractor (FactExtractor | None): For validating drafts with ``answer_facts``.
            Defaults to :meth:`~probelauf.running.extract.Extractor.from_env` when needed; if that
            isn't configured, validation is skipped with a note.
        out (Output): Receives the progress lines: one when a trace starts, one per
            rejected attempt, one before validation, and one per finished trace with the
            elapsed time and an estimate of the time left.
        clock (Callable[[], float]): Seconds, for the time estimates.

    Returns:
        DraftRunSummary: What was done, see :class:`DraftRunSummary`.

    Raises:
        ConfigError: The trace source, policy config or environment isn't usable for
            drafting.
        TraceError: The trace source yields invalid traces.
        RunError: The environment failed to set up.
        LlmError: The drafter model failed.
    """
    policy = load_policy_config(project)
    loaded = load_traces(project.make_trace_source())
    summary = DraftRunSummary(
        traces_read=len(loaded.traces) + loaded.skipped_no_consent,
        only=only,
        limit=limit,
        skipped_no_consent=loaded.skipped_no_consent,
    )
    done = processed_trace_ids(project)
    candidates: list[tuple[Trace, Cut]] = []
    for trace in loaded.traces:
        if only is not None and not fnmatch.fnmatchcase(trace.id, only):
            summary.not_selected_only += 1
            continue
        if trace.id in done:
            summary.skipped_processed += 1
            continue
        cut = select_cut(trace)
        if cut is None:
            summary.skipped_no_feedback += 1
            continue
        candidates.append((trace, cut))
    if limit is not None:
        summary.not_selected_limit = max(0, len(candidates) - limit)
        candidates = candidates[:limit]
    if not candidates:
        out("nothing to draft")
        return summary

    env = project.make_environment()
    if not isinstance(env, DraftingEnvironment):
        raise ConfigError(
            f"{project.environment_factory} returned {type(env).__name__}, which can't be "
            "used for drafting: implement describe() and call_tool() (DraftingEnvironment)"
        )
    agent = project.make_agent(policy)
    try:
        try:
            env.setup()
        except Exception as e:
            raise RunError(f"environment setup failed: {type(e).__name__}: {e}") from e
        inputs = DraftInputs(
            env.describe(),
            policy,
            rejection_reasons(project),
            rejection_reasons_by_trace(project),
        )
        ids = taken_ids(project)
        total = len(candidates)
        out(f"drafting {total} trace(s), up to {project.draft.max_retries + 1} attempt(s) each")
        started = clock()
        for n, (trace, cut) in enumerate(candidates, 1):
            prefix = f"[{n}/{total}] {trace.id}"
            turn = f"turn {cut.turn}" if cut.turn is not None else "turn picked by the drafter"
            out(f"{prefix}  drafting ({turn}, {cut.rating} feedback)")
            trace_started = clock()

            def report(attempt: int, error: str | None, prefix: str = prefix) -> None:
                if error is not None:
                    out(f"{prefix}  attempt {attempt} rejected: {_clip(error)}")

            result = draft_scenario(
                trace,
                cut,
                inputs,
                model,
                env,
                taken_ids=ids,
                max_retries=project.draft.max_retries,
                on_attempt=report,
            )
            summary.attempts += result.attempts
            if result.scenario is None:
                summary.failed[trace.id] = result.errors[-1] if result.errors else "no draft"
                out(
                    f"{prefix}  failed after {result.attempts} attempt(s)"
                    + _timing(clock, trace_started, started, n, total)
                )
                continue
            out(f"{prefix}  validating against {policy.name}")
            extractor = _extractor_for(result.scenario, extractor)
            validation = validate_draft(
                env,
                agent,
                result.scenario,
                config_name=policy.name,
                k=project.draft.validation_k,
                max_steps_default=project.max_steps_default,
                extractor=extractor,
            )
            path = write_draft(project, result, validation)
            ids.add(result.scenario.id)
            summary.drafted.append(result.scenario.id)
            summary.validation[result.scenario.id] = validation.status
            out(
                f"{prefix}  → {path.name}  ({result.attempts} attempt(s), "
                f"validation {validation.status})"
                + _timing(clock, trace_started, started, n, total)
            )
    finally:
        try:
            env.teardown()
        except Exception as e:
            out(f"warning: environment teardown failed: {type(e).__name__}: {e}")
    return summary


def validate_draft(
    env: DraftingEnvironment,
    agent: AgentUnderTest,
    scenario: Scenario,
    *,
    config_name: str,
    k: int,
    max_steps_default: int,
    extractor: FactExtractor | None,
) -> Validation:
    """Run a draft k times against the policy config's agent, without writing a run.

    A draft the policy config fails is likely broken or too strict; the reviewer sees that
    first.

    Args:
        env (DraftingEnvironment): Set up.
        agent (AgentUnderTest): Built from the policy config.
        scenario (Scenario): The finished draft.
        config_name (str): Name of the policy config, for the review file.
        k (int): Runs.
        max_steps_default (int): Step budget if the scenario sets none.
        extractor (FactExtractor | None): Needed if the scenario has ``answer_facts``.

    Returns:
        Validation: ``skipped`` if there are ``answer_facts`` but no extractor.
    """
    if scenario.expected.answer_facts and extractor is None:
        return Validation(
            "skipped",
            config_name,
            [],
            [],
            note="no fact extractor configured (PROBELAUF_EXTRACTOR_MODEL)",
        )
    grade = functools.partial(default_grade, extractor=extractor)
    max_steps = scenario.expected.max_steps or max_steps_default
    attempts = [
        run_attempt(env, agent, scenario, repeat, max_steps, grade) for repeat in range(1, k + 1)
    ]
    results = [r for r, _ in attempts]
    statuses = {r.status for r in results}
    status: ValidationStatus
    if statuses & {"env_error", "harness_error"}:
        status = "error"
    elif "fail" in statuses:
        status = "fail"
    else:
        status = "pass"
    return Validation(status, config_name, results, [t for _, t in attempts])


def _extractor_for(scenario: Scenario, extractor: FactExtractor | None) -> FactExtractor | None:
    """The given extractor, or one from the environment if the scenario needs it."""
    if extractor is not None or not scenario.expected.answer_facts:
        return extractor
    try:
        return Extractor.from_env()
    except ExtractionError:
        return None


def _timing(
    clock: Callable[[], float], trace_started: float, started: float, done: int, total: int
) -> str:
    """``, 2m 06s`` for this trace, plus the estimated time left if traces remain."""
    now = clock()
    text = f", {_duration(now - trace_started)}"
    if done < total:
        text += f", about {_duration((now - started) / done * (total - done))} left"
    return text


def _duration(seconds: float) -> str:
    seconds = round(seconds)
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def _clip(text: str, limit: int = 120) -> str:
    line = text.splitlines()[0] if text else text
    return line if len(line) <= limit else line[: limit - 1] + "…"
