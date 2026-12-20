"""Project configuration: ``.probelauf/probelauf.toml``, adapter factories and agent configs.

Everything Probelauf owns lives in one ``.probelauf/`` folder at the root of the system
under test, separate from the system's own code::

    .probelauf/
        probelauf.toml   adapters, run settings and models
        scenarios/       scenario YAML files
        configs/         agent config YAML files
        drafts/          drafted scenarios waiting for review
        optimizations/   one folder per optimization (gitignored)
"""

import hashlib
import importlib
import importlib.machinery
import json
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import Field, ValidationError

from probelauf._model import Model
from probelauf.core.adapters import AgentUnderTest, Environment, Usage
from probelauf.core.constants import YAML_LINE_BREAKS
from probelauf.drafting.trace import JsonTraceSource, TraceSource
from probelauf.project.constants import (
    DEFAULT_MAX_STEPS,
    DEFAULT_ROUNDS,
    DEFAULT_TEST_SHARE,
    NAME_PATTERN,
    OPTIMIZATIONS_DIR,
    PROJECT_DIR,
    PROJECT_FILE,
)
from probelauf.project.exceptions import ConfigError
from probelauf.project.settings import ModelsSettings, find_env_file


class _Adapters(Model):
    environment: str
    agent: str
    traces: str | None = None


class _Run(Model):
    k: int = Field(default=3, ge=1)
    max_steps_default: int = Field(default=DEFAULT_MAX_STEPS, ge=1)
    scenarios_dir: str = "scenarios"
    configs_dir: str = "configs"


class _Draft(Model):
    policy_config: str | None = None
    traces_dir: str | None = None
    drafts_dir: str = "drafts"
    max_retries: int = Field(default=2, ge=0)
    validation_k: int = Field(default=1, ge=1)


class _Optimize(Model):
    test_share: float = Field(default=DEFAULT_TEST_SHARE, gt=0, lt=1)
    rounds: int = Field(default=DEFAULT_ROUNDS, ge=1)
    system_prompt_field: str = "system_prompt"
    tool_descriptions_field: str | None = "tool_description_overrides"
    optimizer: str | None = None


class Price(Model):
    """The price of one model, per million tokens, in ``[pricing."<model>"]``.

    Attributes:
        input (float): Price per million input tokens.
        output (float): Price per million output tokens.
    """

    input: float = Field(ge=0)
    output: float = Field(ge=0)

    def cost(self, usage: Usage) -> float:
        """Return the cost of the given usage.

        Args:
            usage (Usage): Tokens of one turn.

        Returns:
            float: Cost in the currency of the prices.
        """
        return (usage.input_tokens * self.input + usage.output_tokens * self.output) / 1e6


class _ProjectFile(Model):
    adapters: _Adapters
    run: _Run = _Run()
    draft: _Draft = _Draft()
    optimize: _Optimize = _Optimize()
    models: ModelsSettings = ModelsSettings()
    pricing: dict[str, Price] = {}


@dataclass(frozen=True)
class DraftSettings:
    """The ``[draft]`` section of ``probelauf.toml``.

    Attributes:
        policy_config (str | None): Agent config whose content defines the expected
            behaviour for drafted scenarios. Never the config under test.
        traces_dir (Path | None): Absolute path of a directory with traces in Probelauf's
            JSON format, read by :class:`~probelauf.drafting.trace.JsonTraceSource`. Never
            set together with ``[adapters] traces``.
        drafts_dir (Path): Absolute path of the drafts directory.
        max_retries (int): Drafter retries per trace after an invalid draft.
        validation_k (int): Runs of each draft against the policy config.
    """

    policy_config: str | None
    traces_dir: Path | None
    drafts_dir: Path
    max_retries: int
    validation_k: int


@dataclass(frozen=True)
class OptimizeSettings:
    """The ``[optimize]`` section of ``probelauf.toml``.

    Attributes:
        test_share (float): Expected share of scenarios in the test set, see
            :func:`~probelauf.core.split.split_of`.
        rounds (int): Candidates an optimization tries, unless the command says otherwise.
        system_prompt_field (str): Key of the system prompt in the agent config.
        tool_descriptions_field (str | None): Key of the mapping from tool name to the
            description the agent shows the model instead of the server's. ``None`` (an empty
            string in ``probelauf.toml``) if the agent can't override tool descriptions; then
            only the system prompt is optimized.
        optimizer (str | None): ``module:function`` that returns an
            :class:`~probelauf.optimizing.optimizer.Optimizer`. ``None`` uses the built-in
            :class:`~probelauf.optimizing.optimizer.LlmOptimizer`.
    """

    test_share: float = DEFAULT_TEST_SHARE
    rounds: int = DEFAULT_ROUNDS
    system_prompt_field: str = "system_prompt"
    tool_descriptions_field: str | None = "tool_description_overrides"
    optimizer: str | None = None


@dataclass(frozen=True)
class AgentConfig:
    """An agent config file. Its content is opaque to Probelauf.

    Attributes:
        name (str): File name without extension, e.g. ``"baseline"``.
        data (dict[str, Any]): Parsed YAML, passed to the agent factory.
        sha256 (str): Hash of ``data``, recorded with every run.
    """

    name: str
    data: dict[str, Any]
    sha256: str

    @classmethod
    def from_data(cls, name: str, data: dict[str, Any]) -> "AgentConfig":
        """Make a config that exists only in memory, e.g. a candidate of an optimization.

        Args:
            name (str): Config name, recorded with its runs.
            data (dict[str, Any]): The config's content.

        Returns:
            AgentConfig: The config with its hash.
        """
        return cls(name=name, data=data, sha256=_hash(data))


@dataclass(frozen=True)
class Project:
    """A loaded ``.probelauf/probelauf.toml``.

    Attributes:
        root (Path): The ``.probelauf/`` directory. Relative paths in ``probelauf.toml``
            resolve from here. It and its parent, the project folder, are put on
            ``sys.path`` for factory imports.
        environment_factory (str): ``module:function`` that returns an
            :class:`~probelauf.core.adapters.Environment`.
        agent_factory (str): ``module:function`` that takes a config dict and returns an
            :class:`~probelauf.core.adapters.AgentUnderTest`.
        trace_source_factory (str | None): ``module:function`` that returns a
            :class:`~probelauf.drafting.trace.TraceSource`. Only needed for drafting, and
            only for formats other than Probelauf's own, see :attr:`DraftSettings.traces_dir`.
        k (int): Runs per scenario.
        max_steps_default (int): Step budget for scenarios that don't set ``max_steps``.
        scenarios_dir (Path): Absolute path of the scenarios directory.
        configs_dir (Path): Absolute path of the agent configs directory.
        draft (DraftSettings): Settings for drafting scenarios from traces.
        optimize (OptimizeSettings): Settings for optimizing prompts.
        models (ModelsSettings): The models of extractor, drafter and optimizer.
        pricing (dict[str, Price]): Model name to its :class:`Price`, for the cost of runs.
    """

    root: Path
    environment_factory: str
    agent_factory: str
    trace_source_factory: str | None
    k: int
    max_steps_default: int
    scenarios_dir: Path
    configs_dir: Path
    draft: DraftSettings
    pricing: dict[str, Price] = field(default_factory=dict[str, Price])
    optimize: OptimizeSettings = field(default_factory=OptimizeSettings)
    models: ModelsSettings = field(default_factory=ModelsSettings)

    @property
    def env_file(self) -> Path | None:
        """Path | None: The nearest ``.env`` above the project, where API keys may be."""
        return find_env_file(self.root.parent)

    @property
    def benchmarks_dir(self) -> Path:
        """Path: ``.probelauf/benchmarks/``, the released benchmark manifests."""
        return self.root / "benchmarks"

    @property
    def runs_dir(self) -> Path:
        """Path: ``.probelauf/runs/``, the run results (gitignored)."""
        return self.root / "runs"

    @property
    def optimizations_dir(self) -> Path:
        """Path: ``.probelauf/optimizations/``, one folder per optimization (gitignored)."""
        return self.root / OPTIMIZATIONS_DIR

    def make_environment(self) -> Environment:
        """Call the environment factory.

        Returns:
            Environment: The new :class:`~probelauf.core.adapters.Environment`.

        Raises:
            ConfigError: The factory can't be imported or returns a non-implementation.
        """
        env = import_factory(self.environment_factory, self.root)()
        if not isinstance(env, Environment):
            raise ConfigError(
                f"{self.environment_factory} returned {type(env).__name__}, "
                "which does not implement Environment"
            )
        return env

    def make_trace_source(self) -> TraceSource:
        """Return the trace source: the built-in one for ``traces_dir``, or the factory's.

        Returns:
            TraceSource: A :class:`~probelauf.drafting.trace.JsonTraceSource` if
            ``[draft] traces_dir`` is set, else what the ``[adapters] traces`` factory returns.

        Raises:
            ConfigError: Neither is set, or the factory can't be imported or returns a
                non-implementation.
        """
        if self.draft.traces_dir is not None:
            return JsonTraceSource(self.draft.traces_dir)
        if self.trace_source_factory is None:
            raise ConfigError(
                'no trace source: set `traces_dir = "<folder>"` under [draft] for traces in '
                'Probelauf\'s JSON format, or `traces = "module:function"` under [adapters] '
                "for your own TraceSource, in probelauf.toml"
            )
        source = import_factory(self.trace_source_factory, self.root)()
        if not isinstance(source, TraceSource):
            raise ConfigError(
                f"{self.trace_source_factory} returned {type(source).__name__}, "
                "which does not implement TraceSource"
            )
        return source

    def make_agent(self, config: AgentConfig) -> AgentUnderTest:
        """Call the agent factory with the config's data.

        Args:
            config (AgentConfig): From :func:`load_agent_config`.

        Returns:
            AgentUnderTest: The new :class:`~probelauf.core.adapters.AgentUnderTest`.

        Raises:
            ConfigError: The factory can't be imported or returns a non-implementation.
        """
        agent = import_factory(self.agent_factory, self.root)(config.data)
        if not isinstance(agent, AgentUnderTest):
            raise ConfigError(
                f"{self.agent_factory} returned {type(agent).__name__}, "
                "which does not implement AgentUnderTest"
            )
        return agent


def load_project(path: str | Path = ".") -> Project:
    """Load ``.probelauf/probelauf.toml``.

    Args:
        path (str | Path): A directory to search from, upwards like git does, or the
            ``probelauf.toml`` file itself. The ``.probelauf/`` directory works too.

    Returns:
        Project: The loaded :class:`Project` with absolute paths.

    Raises:
        ConfigError: No project is found, or the file isn't valid TOML or fails validation.
    """
    file = _find_project_file(Path(path).resolve())
    try:
        parsed = _ProjectFile.model_validate(tomllib.loads(file.read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{file}: {e}") from e
    except ValidationError as e:
        raise ConfigError(f"{file}: {e}") from e
    if parsed.adapters.traces is not None and parsed.draft.traces_dir is not None:
        raise ConfigError(f"{file}: set either [adapters] traces or [draft] traces_dir, not both")
    root = file.parent
    traces_dir = parsed.draft.traces_dir
    return Project(
        root=root,
        environment_factory=parsed.adapters.environment,
        agent_factory=parsed.adapters.agent,
        trace_source_factory=parsed.adapters.traces,
        k=parsed.run.k,
        max_steps_default=parsed.run.max_steps_default,
        scenarios_dir=root / parsed.run.scenarios_dir,
        configs_dir=root / parsed.run.configs_dir,
        draft=DraftSettings(
            policy_config=parsed.draft.policy_config,
            traces_dir=root / traces_dir if traces_dir is not None else None,
            drafts_dir=root / parsed.draft.drafts_dir,
            max_retries=parsed.draft.max_retries,
            validation_k=parsed.draft.validation_k,
        ),
        pricing=parsed.pricing,
        optimize=OptimizeSettings(
            test_share=parsed.optimize.test_share,
            rounds=parsed.optimize.rounds,
            system_prompt_field=parsed.optimize.system_prompt_field,
            tool_descriptions_field=parsed.optimize.tool_descriptions_field or None,
            optimizer=parsed.optimize.optimizer,
        ),
        models=parsed.models,
    )


def _find_project_file(path: Path) -> Path:
    """Resolve ``path`` to a ``probelauf.toml``, searching parent directories."""
    if path.is_file():
        return path
    if path.name == PROJECT_DIR and (path / PROJECT_FILE).is_file():
        return path / PROJECT_FILE
    for directory in (path, *path.parents):
        candidate = directory / PROJECT_DIR / PROJECT_FILE
        if candidate.is_file():
            return candidate
    raise ConfigError(f"no {PROJECT_DIR}/{PROJECT_FILE} found in {path} or its parents")


def import_factory(spec: str, root: Path | None = None) -> Callable[..., Any]:
    """Import a factory from a ``"package.module:function"`` spec.

    Args:
        spec (str): The ``module:function`` reference.
        root (Path | None): The ``.probelauf/`` directory. It and its parent are put on
            ``sys.path`` while importing, so an adapter module next to ``probelauf.toml``, or
            a package in the project folder, can be referenced without installing it.
            ``sys.path`` is restored afterwards.

    Returns:
        Callable[..., Any]: The factory.

    Raises:
        ConfigError: The spec is malformed, the module or attribute is missing, or the
            attribute isn't callable.
    """
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ConfigError(f"invalid factory {spec!r}, expected 'module:function'")
    added = [
        str(d) for d in ((root, root.parent) if root is not None else ()) if str(d) not in sys.path
    ]
    sys.path[:0] = added
    try:
        _forget_if_elsewhere(module_name)
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        raise ConfigError(f"cannot import module {module_name!r} for factory {spec!r}: {e}") from e
    finally:
        for d in added:
            sys.path.remove(d)
    try:
        factory = getattr(module, attr)
    except AttributeError as e:
        raise ConfigError(f"module {module_name!r} has no attribute {attr!r}") from e
    if not callable(factory):
        raise ConfigError(f"factory {spec!r} is not callable")
    return factory


def _forget_if_elsewhere(module_name: str) -> None:
    """Drop a cached module (and its submodules) that ``sys.path`` would now find elsewhere.

    Two projects can name their adapter module the same, e.g. ``probelauf_adapters``. Without
    this, the second project would get the first one's module from ``sys.modules``.
    """
    top = module_name.partition(".")[0]
    cached = sys.modules.get(top)
    if cached is None:
        return
    spec = importlib.machinery.PathFinder.find_spec(top, sys.path)
    origin = spec.origin if spec is not None else None
    cached_file = getattr(cached, "__file__", None)
    if origin is None or cached_file is None or Path(origin) == Path(cached_file):
        return
    for name in [n for n in sys.modules if n == top or n.startswith(top + ".")]:
        del sys.modules[name]


def load_agent_config(project: Project, name: str) -> AgentConfig:
    """Load ``<configs_dir>/<name>.yaml`` (or ``.yml``).

    Args:
        project (Project): Provides :attr:`Project.configs_dir`.
        name (str): Config name without extension.

    Returns:
        AgentConfig: The parsed :class:`AgentConfig`, with its hash.

    Raises:
        ConfigError: The name is invalid, the file is missing or isn't a YAML mapping.
    """
    if not NAME_PATTERN.fullmatch(name):
        raise ConfigError(f"invalid config name {name!r}")
    candidates = [project.configs_dir / f"{name}.yaml", project.configs_dir / f"{name}.yml"]
    file = next((c for c in candidates if c.is_file()), None)
    if file is None:
        raise ConfigError(f"config {name!r} not found in {project.configs_dir}")
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"{file}: {e}") from e
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{file}: expected a mapping at the top level")
    mapping = cast(dict[str, Any], data)
    return AgentConfig(name=name, data=mapping, sha256=_hash(mapping))


def dump_agent_config(data: dict[str, Any]) -> str:
    """Render an agent config as YAML, with multi-line strings as literal blocks.

    :func:`load_agent_config` reads the result back to the same data.

    Args:
        data (dict[str, Any]): The config's content.

    Returns:
        str: The YAML text.
    """
    return yaml.dump(data, Dumper=_ConfigDumper, sort_keys=False, allow_unicode=True, width=100)


class _ConfigDumper(yaml.SafeDumper):
    """SafeDumper that writes multi-line strings as ``|`` blocks and escapes odd line breaks."""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    if any(c in data for c in YAML_LINE_BREAKS):
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style='"')
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_str(data)


_ConfigDumper.add_representer(str, _represent_str)


def _hash(data: dict[str, Any]) -> str:
    """sha256 over the canonical JSON of ``data``."""
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_policy_config(project: Project) -> AgentConfig:
    """Load the agent config that defines the expected behaviour for drafting.

    Args:
        project (Project): Provides :attr:`DraftSettings.policy_config`.

    Returns:
        AgentConfig: The config named by ``[draft] policy_config``.

    Raises:
        ConfigError: ``policy_config`` isn't set, or the config can't be loaded.
    """
    name = project.draft.policy_config
    if name is None:
        raise ConfigError(
            'drafting needs a policy: set `policy_config = "<config name>"` under [draft] in '
            "probelauf.toml. Its content defines the expected behaviour; use your reference "
            "config, never the one under test"
        )
    return load_agent_config(project, name)
