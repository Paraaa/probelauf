"""The runner: execute scenarios k times against an agent config and record everything.

Per scenario and repeat::

    env.reset(scenario)          exception → ResetError
    before = env.snapshot()      exception → SnapshotError
    turn = agent.send(...)       exception → AgentError
    after = env.snapshot()       exception → SnapshotError
    checks = grade(...)          exception → GradingError

Each becomes a result with status ``error``, and the run continues with the next repeat.
"""

import fnmatch
import functools
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from probelauf.core.adapters import AgentTurn, AgentUnderTest, Environment, Snapshot, Usage
from probelauf.core.constants import INACTION_WARNING
from probelauf.core.scenario import Scenario, load_scenarios
from probelauf.core.split import Split, in_split
from probelauf.project.config import (
    AgentConfig,
    Price,
    Project,
    load_agent_config,
)
from probelauf.project.constants import DEFAULT_MAX_STEPS, DRAFT
from probelauf.project.settings import ExtractorEndpoint, find_env_file
from probelauf.project.store import (
    Check,
    Result,
    RunWriter,
    Status,
    Transcript,
    load_benchmark,
)
from probelauf.running.events import (
    AttemptFinished,
    Notice,
    RunEvent,
    RunInterrupted,
    RunListener,
    RunStarted,
)
from probelauf.running.exceptions import (
    AgentError,
    AttemptError,
    GradingError,
    ResetError,
    RunError,
    SetupError,
    SnapshotError,
)
from probelauf.running.extract import Extractor, FactExtractor
from probelauf.running.grade import grade as default_grade

type Grader = Callable[[Scenario, AgentTurn, Snapshot, Snapshot], list[Check]]
"""Grades one repeat: ``(scenario, turn, before, after) -> checks``."""


@contextmanager
def running_environment(
    env: Environment, on_event: Callable[[Notice], None] | None = None
) -> Generator[None]:
    """Set up ``env`` for the ``with`` block and tear it down afterwards.

    ``env.teardown()`` is called once ``env.setup()`` has started, also when setup or the
    block fails or is interrupted. A failing teardown is reported as a :class:`Notice` and
    not raised, so it never hides the block's own error.

    Args:
        env (Environment): The environment.
        on_event (Callable[[Notice], None] | None): Receives the notice if teardown fails.

    Yields:
        None: Inside the block, the environment is set up.

    Raises:
        SetupError: ``env.setup()`` failed.
    """
    try:
        try:
            env.setup()
        except Exception as e:
            raise SetupError(f"environment setup failed: {_describe(e)}") from e
        yield
    finally:
        try:
            env.teardown()
        except Exception as e:
            if on_event is not None:
                on_event(Notice(f"environment teardown failed: {_describe(e)}"))


def run(
    project: Project,
    config_name: str,
    benchmark: str | None = None,
    k: int | None = None,
    scenario_filter: str | None = None,
    *,
    split: Split | None = None,
    extractor: FactExtractor | None = None,
    grade: Grader | None = None,
    on_event: RunListener | None = None,
) -> str:
    """Run a benchmark, or the current scenarios, with one agent config.

    Args:
        project (Project): From :func:`~probelauf.project.config.load_project`.
        config_name (str): Agent config in :attr:`~probelauf.project.config.Project.configs_dir`.
        benchmark (str | None): Released benchmark name. ``None`` runs the current
            scenarios as a :data:`~probelauf.project.constants.DRAFT` run.
        k (int | None): Repeats per scenario, defaults to
            :attr:`~probelauf.project.config.Project.k`.
        scenario_filter (str | None): Glob on the scenario id, e.g. ``"invoice-*"``.
        split (Split | None): Run only the training or the test set, see
            :mod:`probelauf.core.split`. Recorded in ``run.json``.
        extractor (FactExtractor | None): Fact extractor for ``answer_facts``. Defaults to
            one from :class:`~probelauf.project.settings.ExtractorEndpoint` if a scenario needs one.
        grade (Grader | None): Grades each repeat, see :data:`Grader`. Defaults to
            :func:`~probelauf.running.grade.grade` with ``extractor``.
        on_event (RunListener | None): Receives the progress, see
            :mod:`~probelauf.running.events`.

    Returns:
        str: The run id, see :class:`~probelauf.project.store.RunWriter`.

    Raises:
        ConfigError: The config or an adapter factory is invalid, or a scenario needs a fact
            extractor and ``PROBELAUF_EXTRACTOR_*`` isn't set or is invalid.
        ScenarioError: A scenario file is invalid (draft runs).
        StoreError: The benchmark doesn't exist or doesn't match its scenarios.
        RunError: No scenario matches ``scenario_filter`` and ``split``.
        SetupError: The environment setup failed.
    """
    config = load_agent_config(project, config_name)
    scenarios = select_scenarios(project, benchmark, scenario_filter, split)
    emit = on_event or _ignore
    for s in scenarios:
        if s.passes_inaction:
            emit(Notice(f"{s.id}: {INACTION_WARNING}"))
    if extractor is None and grade is None and any(s.expected.answer_facts for s in scenarios):
        settings = ExtractorEndpoint.load(find_env_file(project.root.parent))
        extractor = Extractor.from_settings(settings)

    return run_scenarios(
        project.make_environment(),
        project.make_agent(config),
        config,
        scenarios,
        runs_dir=project.runs_dir,
        benchmark=benchmark or DRAFT,
        k=k or project.k,
        max_steps_default=project.max_steps_default,
        pricing=project.pricing,
        extractor=extractor,
        grade=grade,
        on_event=on_event,
        split=split,
    )


def select_scenarios(
    project: Project,
    benchmark: str | None,
    scenario_filter: str | None = None,
    split: Split | None = None,
) -> list[Scenario]:
    """Load the scenarios a run covers.

    Args:
        project (Project): The project.
        benchmark (str | None): Released benchmark name, or ``None`` for the current
            scenarios.
        scenario_filter (str | None): Glob on the scenario id.
        split (Split | None): Keep only the training or the test set, by
            :attr:`~probelauf.project.config.OptimizeSettings.test_share`.

    Returns:
        list[Scenario]: The scenarios, in order. Never empty.

    Raises:
        ScenarioError: A scenario file is invalid (current scenarios).
        StoreError: The benchmark doesn't exist or doesn't match its scenarios.
        RunError: No scenario is left after ``scenario_filter`` and ``split``.
    """
    if benchmark is None:
        scenarios = load_scenarios(project.scenarios_dir)
    else:
        scenarios = load_benchmark(project, benchmark)
    if scenario_filter is not None:
        scenarios = [s for s in scenarios if fnmatch.fnmatchcase(s.id, scenario_filter)]
    if split is not None:
        scenarios = in_split(scenarios, split, project.optimize.test_share)
    if not scenarios:
        parts = [f"match {scenario_filter!r}" if scenario_filter else ""]
        if split is not None:
            parts.append(
                f"are in the {split} set (test_share = {project.optimize.test_share} in "
                "[optimize] of probelauf.toml)"
            )
        reason = " and ".join(p for p in parts if p)
        raise RunError(f"no scenarios {reason}" if reason else "no scenarios")
    return scenarios


def run_scenarios(
    env: Environment,
    agent: AgentUnderTest,
    config: AgentConfig,
    scenarios: list[Scenario],
    *,
    runs_dir: Path,
    benchmark: str,
    k: int,
    max_steps_default: int = DEFAULT_MAX_STEPS,
    pricing: dict[str, Price] | None = None,
    extractor: FactExtractor | None = None,
    grade: Grader | None = None,
    on_event: RunListener | None = None,
    split: Split | None = None,
) -> str:
    """Run the given scenarios k times with ready-made adapters.

    :func:`run` loads everything and calls this. ``env.teardown()`` is always called once
    ``env.setup()`` has started, also on errors and Ctrl-C. Ctrl-C stops the run cleanly:
    results written so far stay, and ``run.json`` gets ``"interrupted": true``.

    Needs no project: a script can run scenarios it built in code into any directory.

    Args:
        env (Environment): The system under test.
        agent (AgentUnderTest): The agent, built from ``config``.
        config (AgentConfig): Recorded in ``run.json``.
        scenarios (list[Scenario]): What to run, in order.
        runs_dir (Path): Where the run directory is created, e.g.
            :attr:`~probelauf.project.config.Project.runs_dir`.
        benchmark (str): Benchmark name, or :data:`~probelauf.project.constants.DRAFT`.
        k (int): Repeats per scenario.
        max_steps_default (int): Step budget for scenarios that don't set ``max_steps``.
        pricing (dict[str, Price] | None): Model prices for the cost of each attempt, see
            :func:`run_attempt`.
        extractor (FactExtractor | None): Fact extractor for ``answer_facts``. Its model is
            recorded in ``run.json``.
        grade (Grader | None): Grades each repeat. Defaults to
            :func:`~probelauf.running.grade.grade` with ``extractor``.
        on_event (RunListener | None): Receives the progress, see
            :mod:`~probelauf.running.events`.
        split (Split | None): The scenario set ``scenarios`` was taken from, recorded in
            ``run.json``.

    Returns:
        str: The run id.

    Raises:
        SetupError: ``env.setup()`` failed.
    """
    with running_environment(env, on_event):
        return run_set_up(
            env,
            agent,
            config,
            scenarios,
            runs_dir=runs_dir,
            benchmark=benchmark,
            k=k,
            max_steps_default=max_steps_default,
            pricing=pricing,
            extractor=extractor,
            grade=grade,
            on_event=on_event,
            split=split,
        )


def run_set_up(
    env: Environment,
    agent: AgentUnderTest,
    config: AgentConfig,
    scenarios: list[Scenario],
    *,
    runs_dir: Path,
    benchmark: str,
    k: int,
    max_steps_default: int = DEFAULT_MAX_STEPS,
    pricing: dict[str, Price] | None = None,
    extractor: FactExtractor | None = None,
    grade: Grader | None = None,
    on_event: RunListener | None = None,
    split: Split | None = None,
) -> str:
    """Run the given scenarios k times in an environment that is already set up.

    Like :func:`run_scenarios`, without setting up and tearing down ``env``: for several
    runs in one environment, inside :func:`running_environment`.

    Args:
        env (Environment): Set up.
        agent (AgentUnderTest): The agent, built from ``config``.
        config (AgentConfig): Recorded in ``run.json``.
        scenarios (list[Scenario]): What to run, in order.
        runs_dir (Path): Where the run directory is created.
        benchmark (str): Benchmark name, or :data:`~probelauf.project.constants.DRAFT`.
        k (int): Repeats per scenario.
        max_steps_default (int): Step budget for scenarios that don't set ``max_steps``.
        pricing (dict[str, Price] | None): Model prices for the cost of each attempt.
        extractor (FactExtractor | None): Fact extractor for ``answer_facts``.
        grade (Grader | None): Grades each repeat. Defaults to
            :func:`~probelauf.running.grade.grade` with ``extractor``.
        on_event (RunListener | None): Receives the progress.
        split (Split | None): The scenario set ``scenarios`` was taken from.

    Returns:
        str: The run id.
    """
    if grade is None:
        grade = functools.partial(default_grade, extractor=extractor)
    extractor_model = extractor.model if extractor is not None else None
    emit = on_event or _ignore
    with RunWriter(runs_dir, benchmark, config, env.version(), k, extractor_model, split) as writer:
        emit(RunStarted(writer.run_id, config.name, len(scenarios), k))
        try:
            for scenario in scenarios:
                max_steps = scenario.expected.max_steps or max_steps_default
                for repeat in range(1, k + 1):
                    result, transcript = run_attempt(
                        env, agent, scenario, repeat, max_steps, grade, pricing=pricing
                    )
                    writer.write(result, transcript)
                    emit(AttemptFinished(result))
        except KeyboardInterrupt:
            writer.close(interrupted=True)
            emit(RunInterrupted(writer.run_id))
    return writer.run_id


def run_attempt(
    env: Environment,
    agent: AgentUnderTest,
    scenario: Scenario,
    repeat: int,
    max_steps: int,
    grade: Grader,
    *,
    pricing: dict[str, Price] | None = None,
) -> tuple[Result, Transcript]:
    """Run one repeat of one scenario: reset, snapshot, send, snapshot, grade.

    Every exception becomes an error result: it is wrapped in the
    :class:`~probelauf.running.exceptions.AttemptError` of its stage (:class:`ResetError`,
    :class:`SnapshotError`, :class:`AgentError`, :class:`GradingError`), whose class name
    and message the result records, with status ``error``. So this never raises for a broken
    environment or agent. Nothing is written to disk.

    Args:
        env (Environment): Set up.
        agent (AgentUnderTest): The agent.
        scenario (Scenario): The scenario.
        repeat (int): 1-based repeat number, recorded in the result.
        max_steps (int): Step budget passed to the agent.
        grade (Grader): Grades the attempt, see :data:`Grader`.
        pricing (dict[str, Price] | None): Model name to price. If the agent reports usage
            without a cost, and its model has a price, the cost is computed from it.

    Returns:
        tuple[Result, Transcript]: The graded result and everything that happened.
    """
    start = time.monotonic()
    transcript = Transcript(
        scenario_id=scenario.id,
        repeat=repeat,
        history=scenario.user.history,
        opening_message=scenario.user.opening_message,
    )

    steps: int | None = None
    usage: Usage | None = None

    def finish(
        checks: list[Check] | None = None, error: AttemptError | None = None
    ) -> tuple[Result, Transcript]:
        status: Status = (
            "error" if error else "pass" if all(c.passed for c in checks or []) else "fail"
        )
        result = Result(
            scenario_id=scenario.id,
            scenario_version=scenario.version,
            repeat=repeat,
            status=status,
            checks=checks or [],
            error=str(error) if error else None,
            error_type=type(error).__name__ if error else None,
            duration_s=round(time.monotonic() - start, 3),
            steps=steps,
            usage=usage,
        )
        return result, transcript

    try:
        env.reset(scenario)
    except Exception as e:
        return finish(error=ResetError(_describe(e)))
    try:
        before = env.snapshot()
    except Exception as e:
        return finish(error=SnapshotError(f"before the turn: {_describe(e)}"))
    transcript = transcript.model_copy(update={"snapshot_before": before})

    try:
        turn = agent.send(
            scenario.user.opening_message,
            env.mcp_servers(),
            max_steps,
            history=list(scenario.user.history),
        )
    except Exception as e:
        return finish(error=AgentError(_describe(e)))
    transcript = transcript.model_copy(update={"reply": turn.reply, "tool_calls": turn.tool_calls})
    steps, usage = turn.steps, _with_cost(turn.usage, pricing or {})

    try:
        after = env.snapshot()
    except Exception as e:
        return finish(error=SnapshotError(f"after the turn: {_describe(e)}"))
    transcript = transcript.model_copy(update={"snapshot_after": after})

    try:
        checks = grade(scenario, turn, before, after)
    except Exception as e:
        return finish(error=GradingError(_describe(e)))
    facts = next((c.data.extracted for c in checks if c.data and c.data.extracted), None)
    if facts is not None:
        transcript = transcript.model_copy(update={"extracted_facts": facts})
    return finish(checks)


def _with_cost(usage: Usage | None, pricing: dict[str, Price]) -> Usage | None:
    """The usage with its cost from ``pricing``, unless it has one or its model has no price."""
    if usage is None or usage.cost is not None or usage.model not in pricing:
        return usage
    return usage.model_copy(update={"cost": pricing[usage.model].cost(usage)})


def _ignore(event: RunEvent) -> None:
    """Drop an event; the listener when nobody listens."""


def _describe(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"
