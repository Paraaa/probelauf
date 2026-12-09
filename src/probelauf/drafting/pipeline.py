"""The drafting pipeline behind ``probelauf draft``.

Per trace: skip it if it has no consent, was processed before or has no feedback; cut it;
draft a scenario (:func:`~probelauf.drafting.draft.draft_scenario`, with ground truth by execution);
run the draft against the policy config; write it with its review file.
"""

import fnmatch
import functools
import time
from collections.abc import Callable

from probelauf._model import Model
from probelauf.core.adapters import AgentUnderTest, DraftingEnvironment, FixtureBuilder
from probelauf.core.scenario import Scenario
from probelauf.drafting.cut import Cut, select_cut
from probelauf.drafting.draft import DraftInputs, DraftModel, draft_scenario
from probelauf.drafting.events import (
    AttemptRejected,
    DraftEvent,
    DraftingStarted,
    DraftListener,
    DraftValidating,
    DraftWritten,
    TraceFailed,
    TraceStarted,
)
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
from probelauf.project.config import Project, load_policy_config
from probelauf.project.exceptions import ConfigError
from probelauf.project.settings import ExtractorEndpoint, find_env_file
from probelauf.running.extract import Extractor, FactExtractor
from probelauf.running.grade import grade as default_grade
from probelauf.running.run import run_attempt, running_environment


class DraftRunSummary(Model):
    """What one ``probelauf draft`` run did, as the command prints it.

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
        drafted (dict[str, ValidationStatus]): Id of each draft written to its validation
            status, in the order they were written.
        failed (dict[str, str]): Trace id to the last error, for traces without a draft.
        attempts (int): Drafter model calls in total.
    """

    traces_read: int = 0
    only: str | None = None
    limit: int | None = None
    not_selected_only: int = 0
    not_selected_limit: int = 0
    skipped_no_consent: int = 0
    skipped_processed: int = 0
    skipped_no_feedback: int = 0
    drafted: dict[str, ValidationStatus] = {}
    failed: dict[str, str] = {}
    attempts: int = 0


def draft_traces(
    project: Project,
    model: DraftModel,
    *,
    only: str | None = None,
    limit: int | None = None,
    extractor: FactExtractor | None = None,
    on_event: DraftListener | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> DraftRunSummary:
    """Draft scenarios from the project's traces and write them for review.

    Args:
        project (Project): Needs ``[adapters] traces`` and ``[draft] policy_config``.
        model (DraftModel): The drafter model.
        only (str | None): Glob on trace ids, e.g. ``"c-00*"``.
        limit (int | None): Draft at most this many traces.
        extractor (FactExtractor | None): For validating drafts with ``answer_facts``.
            Defaults to one from :class:`~probelauf.project.settings.ExtractorEndpoint` when
            needed; if ``PROBELAUF_EXTRACTOR_MODEL`` isn't set, validation is skipped with a
            note.
        on_event (DraftListener | None): Receives the progress, see
            :mod:`~probelauf.drafting.events`.
        clock (Callable[[], float]): Seconds, for the time spent per trace.

    Returns:
        DraftRunSummary: What was done, see :class:`DraftRunSummary`.

    Raises:
        ConfigError: The trace source, policy config or environment isn't usable for
            drafting.
        TraceError: The trace source yields invalid traces.
        RunError: The environment failed to set up.
        LlmError: The drafter model failed.
    """
    emit = on_event or _ignore
    policy = load_policy_config(project)
    loaded = load_traces(project.make_trace_source())
    done = processed_trace_ids(project)
    not_selected_only = skipped_processed = skipped_no_feedback = 0
    candidates: list[tuple[Trace, Cut]] = []
    for trace in loaded.traces:
        if only is not None and not fnmatch.fnmatchcase(trace.id, only):
            not_selected_only += 1
            continue
        if trace.id in done:
            skipped_processed += 1
            continue
        cut = select_cut(trace)
        if cut is None:
            skipped_no_feedback += 1
            continue
        candidates.append((trace, cut))
    not_selected_limit = 0
    if limit is not None:
        not_selected_limit = max(0, len(candidates) - limit)
        candidates = candidates[:limit]
    drafted: dict[str, ValidationStatus] = {}
    failed: dict[str, str] = {}
    attempts = 0

    def summary() -> DraftRunSummary:
        return DraftRunSummary(
            traces_read=len(loaded.traces) + loaded.skipped_no_consent,
            only=only,
            limit=limit,
            not_selected_only=not_selected_only,
            not_selected_limit=not_selected_limit,
            skipped_no_consent=loaded.skipped_no_consent,
            skipped_processed=skipped_processed,
            skipped_no_feedback=skipped_no_feedback,
            drafted=drafted,
            failed=failed,
            attempts=attempts,
        )

    if not candidates:
        return summary()

    env = project.make_environment()
    if not isinstance(env, DraftingEnvironment):
        raise ConfigError(
            f"{project.environment_factory} returned {type(env).__name__}, which can't be "
            "used for drafting: implement describe() and call_tool() (DraftingEnvironment)"
        )
    agent = project.make_agent(policy)
    with running_environment(env, emit):
        inputs = DraftInputs(
            env.describe(),
            policy,
            rejection_reasons(project),
            rejection_reasons_by_trace(project),
            env if isinstance(env, FixtureBuilder) else None,
        )
        ids = taken_ids(project)
        emit(DraftingStarted(len(candidates), project.draft.max_retries + 1))
        for n, (trace, cut) in enumerate(candidates, 1):
            emit(TraceStarted(n, trace.id, cut.turn, cut.rating))
            started = clock()

            def report(attempt: int, error: str | None, trace_id: str = trace.id) -> None:
                if error is not None:
                    emit(AttemptRejected(trace_id, attempt, error))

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
            attempts += result.attempts
            if result.scenario is None:
                error = result.errors[-1] if result.errors else "no draft"
                failed[trace.id] = error
                emit(TraceFailed(trace.id, result.attempts, error, clock() - started))
                continue
            emit(DraftValidating(trace.id, policy.name))
            extractor = _extractor_for(result.scenario, extractor, project)
            validation = validate_draft(
                env,
                agent,
                result.scenario,
                config_name=policy.name,
                k=project.draft.validation_k,
                max_steps_default=project.max_steps_default,
                extractor=extractor,
            )
            write_draft(project, result, validation)
            ids.add(result.scenario.id)
            drafted[result.scenario.id] = validation.status
            emit(
                DraftWritten(
                    trace.id,
                    result.scenario.id,
                    result.attempts,
                    validation.status,
                    clock() - started,
                )
            )
    return summary()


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
    if "error" in statuses:
        status = "error"
    elif "fail" in statuses:
        status = "fail"
    else:
        status = "pass"
    return Validation(status, config_name, results, [t for _, t in attempts])


def _extractor_for(
    scenario: Scenario, extractor: FactExtractor | None, project: Project
) -> FactExtractor | None:
    """The given extractor, or one from the settings if the scenario needs it and has one."""
    if extractor is not None or not scenario.expected.answer_facts:
        return extractor
    settings = ExtractorEndpoint.find(find_env_file(project.root.parent))
    return Extractor.from_settings(settings) if settings else None


def _ignore(event: DraftEvent) -> None:
    """Drop an event; the listener when nobody listens."""
