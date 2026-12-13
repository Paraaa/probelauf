"""Probelauf as the metric of an optimizer: run changed prompts on the training or test set.

:class:`Evaluator` sets up the environment once and runs one config after another in it.
:func:`~probelauf.optimizing.optimize.optimize` uses it for its own loop; an optimizer with a
loop of its own, such as GEPA, can call it as its metric.

Example::

    with Evaluator(project, "baseline", "v1", k=3) as evaluator:
        before = evaluator.evaluate(evaluator.prompts, "train", "baseline")
        changed = evaluator.prompts.model_copy(update={"system_prompt": "..."})
        after = evaluator.evaluate(changed, "train", "candidate")
"""

import dataclasses
from contextlib import ExitStack
from dataclasses import dataclass
from types import TracebackType
from typing import Self

from probelauf._model import Model
from probelauf.comparing.compare import Metrics, metrics
from probelauf.core.adapters import DraftingEnvironment, Environment, ToolSpec
from probelauf.core.scenario import Scenario
from probelauf.core.split import Split, in_split
from probelauf.core.toolcall import ToolCall
from probelauf.optimizing.exceptions import OptimizeError
from probelauf.optimizing.prompts import Prompts, apply_prompts, read_prompts
from probelauf.project.config import AgentConfig, Project, load_agent_config
from probelauf.project.settings import ExtractorEndpoint, find_env_file
from probelauf.project.store import Run, Status, load_benchmark, load_run, load_transcript
from probelauf.running.events import Notice, RunEvent, RunListener
from probelauf.running.extract import Extractor, FactExtractor
from probelauf.running.run import run_set_up, running_environment


class FailedCheckFeedback(Model):
    """A check that didn't pass.

    Attributes:
        name (str): The check, e.g. ``end_state[0]``.
        detail (str | None): Why it failed.
    """

    name: str
    detail: str | None = None


class AttemptFeedback(Model):
    """What happened in one attempt that didn't pass, for an optimizer to learn from.

    Attributes:
        scenario_id (str): The scenario.
        repeat (int): 1-based repeat number.
        status (Status): ``fail`` or ``error``.
        message (str): The user message under test.
        history (int): Messages before it in the conversation.
        reply (str | None): The agent's reply, ``None`` if it didn't reply.
        tool_calls (list[ToolCall]): Every tool call of the turn, with results.
        failed_checks (list[FailedCheckFeedback]): The checks that failed.
        error (str | None): The error, for ``error`` attempts.
    """

    scenario_id: str
    repeat: int
    status: Status
    message: str
    history: int = 0
    reply: str | None = None
    tool_calls: list[ToolCall] = []
    failed_checks: list[FailedCheckFeedback] = []
    error: str | None = None


@dataclass(frozen=True)
class Evaluation:
    """One config's run on one scenario set.

    Attributes:
        config (AgentConfig): The config that ran.
        prompts (Prompts): Its prompts.
        split (Split): The scenario set.
        run (Run): The run, stored in the project's runs like any other.
        metrics (Metrics): Its summary numbers.
        failures (list[AttemptFeedback]): Every attempt that didn't pass, by scenario and
            repeat.
    """

    config: AgentConfig
    prompts: Prompts
    split: Split
    run: Run
    metrics: Metrics
    failures: list[AttemptFeedback]

    @property
    def success_rate(self) -> float | None:
        """Float | None: Passed results / valid results, see :class:`Metrics`."""
        return self.metrics.success_rate


class Evaluator:
    """Run configs with changed prompts on one benchmark, in an environment set up once.

    Use it as a context manager: entering sets up the environment, leaving tears it down.

    Attributes:
        project (Project): The project.
        config (AgentConfig): The config every candidate starts from.
        benchmark (str): The released benchmark.
        k (int): Repeats per scenario.
        settings (OptimizeSettings): ``[optimize]`` of the project; without
            ``tool_descriptions_field`` if the environment can't describe its tools.
    """

    def __init__(
        self,
        project: Project,
        config_name: str,
        benchmark: str,
        *,
        k: int | None = None,
        extractor: FactExtractor | None = None,
        on_event: RunListener | None = None,
    ) -> None:
        """Load the config and the benchmark. Nothing runs yet.

        Args:
            project (Project): From :func:`~probelauf.project.config.load_project`.
            config_name (str): The agent config to start from.
            benchmark (str): A released benchmark; optimizing needs a fixed set of scenarios.
            k (int | None): Repeats per scenario, defaults to the project's ``k``.
            extractor (FactExtractor | None): Fact extractor for ``answer_facts``. Defaults
                to one from :class:`~probelauf.project.settings.ExtractorEndpoint` if a
                scenario needs one.
            on_event (RunListener | None): Receives the events of every run.

        Raises:
            ConfigError: The config can't be loaded, or a scenario needs a fact extractor
                and ``PROBELAUF_EXTRACTOR_*`` isn't set.
            StoreError: The benchmark doesn't exist or doesn't match its scenarios.
        """
        self.project = project
        self.config = load_agent_config(project, config_name)
        self.benchmark = benchmark
        self.k = k or project.k
        self.settings = project.optimize
        self._scenarios = load_benchmark(project, benchmark)
        if extractor is None and any(s.expected.answer_facts for s in self._scenarios):
            settings = ExtractorEndpoint.load(find_env_file(project.root.parent))
            extractor = Extractor.from_settings(settings)
        self._extractor = extractor
        self._on_event = on_event
        self._stack = ExitStack()
        self._env: Environment | None = None
        self._tools: list[ToolSpec] = []
        self._prompts: Prompts | None = None

    def __enter__(self) -> Self:
        """Set up the environment and read the starting prompts.

        Returns:
            Evaluator: Itself.

        Raises:
            ConfigError: The environment factory is invalid.
            SetupError: The environment setup failed.
            OptimizeError: The config's prompts can't be read.
        """
        env = self.project.make_environment()
        with ExitStack() as stack:
            stack.enter_context(running_environment(env, self._notice))
            if self.settings.tool_descriptions_field is None:
                self._tools = []
            elif isinstance(env, DraftingEnvironment):
                self._tools = env.describe().tools
            else:
                self._notice(
                    Notice(
                        "the environment can't describe its tools (no describe()), "
                        "so only the system prompt is optimized"
                    )
                )
                self.settings = dataclasses.replace(self.settings, tool_descriptions_field=None)
            self._prompts = read_prompts(self.config, self.settings, self._tools)
            self._env = env
            self._stack = stack.pop_all()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Tear the environment down."""
        self._env = None
        self._stack.close()

    @property
    def prompts(self) -> Prompts:
        """Prompts: The starting config's prompts. Valid inside the ``with`` block."""
        if self._prompts is None:
            raise RuntimeError("use the Evaluator in a with block")
        return self._prompts

    @property
    def tools(self) -> list[ToolSpec]:
        """list[ToolSpec]: The tools with the server's descriptions; empty if they can't change."""
        return self._tools

    def scenarios(self, split: Split) -> list[Scenario]:
        """Return the benchmark's scenarios in one set.

        Args:
            split (Split): The set.

        Returns:
            list[Scenario]: Its scenarios, in benchmark order.
        """
        return in_split(self._scenarios, split, self.settings.test_share)

    def config_for(self, prompts: Prompts, name: str) -> AgentConfig:
        """Return the starting config with other prompts, see :func:`apply_prompts`.

        Args:
            prompts (Prompts): The prompts.
            name (str): Name of the new config, recorded with its runs.

        Returns:
            AgentConfig: The config, in memory.

        Raises:
            ProposalError: The prompts can't be written into the config.
        """
        return apply_prompts(self.config, prompts, self.settings, self._tools, name)

    def evaluate(self, prompts: Prompts, split: Split, name: str) -> Evaluation:
        """Run the starting config with other prompts on one scenario set.

        Args:
            prompts (Prompts): The prompts to measure.
            split (Split): The scenario set.
            name (str): Name of the config, recorded with the run.

        Returns:
            Evaluation: The run and what failed.

        Raises:
            ProposalError: The prompts can't be written into the config.
            ConfigError: The agent factory rejects the config.
            OptimizeError: The set has no scenarios.
        """
        return self.evaluate_config(self.config_for(prompts, name), split, prompts)

    def evaluate_config(
        self, config: AgentConfig, split: Split, prompts: Prompts | None = None
    ) -> Evaluation:
        """Run a config on one scenario set.

        Args:
            config (AgentConfig): The config.
            split (Split): The scenario set.
            prompts (Prompts | None): The config's prompts, read from it if not given.

        Returns:
            Evaluation: The run and what failed.

        Raises:
            ConfigError: The agent factory rejects the config.
            OptimizeError: The set has no scenarios, or the config's prompts can't be read.
            KeyboardInterrupt: The run was interrupted; its results so far are saved.
        """
        if self._env is None:
            raise RuntimeError("use the Evaluator in a with block")
        scenarios = self.scenarios(split)
        if not scenarios:
            raise OptimizeError(
                f"benchmark {self.benchmark!r} has no scenarios in the {split} set; change "
                "`test_share` under [optimize] in probelauf.toml"
            )
        if prompts is None:
            prompts = read_prompts(config, self.settings, self._tools)
        run_id = run_set_up(
            self._env,
            self.project.make_agent(config),
            config,
            scenarios,
            runs_dir=self.project.runs_dir,
            benchmark=self.benchmark,
            k=self.k,
            max_steps_default=self.project.max_steps_default,
            pricing=self.project.pricing,
            extractor=self._extractor,
            on_event=self._on_event,
            split=split,
        )
        run = load_run(self.project, run_id)
        if run.info.interrupted:
            raise KeyboardInterrupt
        return Evaluation(
            config=config,
            prompts=prompts,
            split=split,
            run=run,
            metrics=metrics(run.results),
            failures=self._failures(run, scenarios),
        )

    def _failures(self, run: Run, scenarios: list[Scenario]) -> list[AttemptFeedback]:
        """The attempts of the run that didn't pass, with their transcripts."""
        by_id = {s.id: s for s in scenarios}
        failures: list[AttemptFeedback] = []
        for r in sorted(run.results, key=lambda r: (r.scenario_id, r.repeat)):
            if r.status == "pass":
                continue
            t = load_transcript(self.project, run.info.run_id, r.scenario_id, r.repeat)
            failures.append(
                AttemptFeedback(
                    scenario_id=r.scenario_id,
                    repeat=r.repeat,
                    status=r.status,
                    message=t.opening_message,
                    history=len(by_id[r.scenario_id].user.history),
                    reply=t.reply,
                    tool_calls=t.tool_calls,
                    failed_checks=[
                        FailedCheckFeedback(name=c.name, detail=c.detail)
                        for c in r.checks
                        if not c.passed
                    ],
                    error=r.error_label,
                )
            )
        return failures

    def _notice(self, event: RunEvent) -> None:
        if self._on_event is not None:
            self._on_event(event)
