"""Project configuration: ``probelauf.toml``, adapter factories and agent configs."""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from probelauf.adapters import AgentUnderTest, Environment

PROJECT_FILE = "probelauf.toml"
_CONFIG_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ConfigError(ValueError):
    """The project, a factory or an agent config is missing or invalid."""


class _Adapters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment: str
    agent: str


class _Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    k: int = Field(default=3, ge=1)
    max_steps_default: int = Field(default=10, ge=1)
    scenarios_dir: str = "scenarios"
    configs_dir: str = "configs"


class _ProjectFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adapters: _Adapters
    run: _Run = _Run()


@dataclass(frozen=True)
class AgentConfig:
    name: str
    data: dict[str, Any]
    sha256: str


@dataclass(frozen=True)
class Project:
    root: Path
    environment_factory: str
    agent_factory: str
    k: int
    max_steps_default: int
    scenarios_dir: Path
    configs_dir: Path

    def make_environment(self) -> Environment:
        env = import_factory(self.environment_factory, self.root)()
        if not isinstance(env, Environment):
            raise ConfigError(
                f"{self.environment_factory} returned {type(env).__name__}, "
                "which does not implement Environment"
            )
        return env

    def make_agent(self, config: AgentConfig) -> AgentUnderTest:
        agent = import_factory(self.agent_factory, self.root)(config.data)
        if not isinstance(agent, AgentUnderTest):
            raise ConfigError(
                f"{self.agent_factory} returned {type(agent).__name__}, "
                "which does not implement AgentUnderTest"
            )
        return agent


def load_project(path: str | Path = ".") -> Project:
    """Load ``probelauf.toml`` from a project directory (or the file path itself)."""
    path = Path(path).resolve()
    file = path if path.is_file() else path / PROJECT_FILE
    if not file.is_file():
        raise ConfigError(f"no {PROJECT_FILE} found in {path}")
    try:
        parsed = _ProjectFile.model_validate(tomllib.loads(file.read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{file}: {e}") from e
    except ValidationError as e:
        raise ConfigError(f"{file}: {e}") from e
    root = file.parent
    return Project(
        root=root,
        environment_factory=parsed.adapters.environment,
        agent_factory=parsed.adapters.agent,
        k=parsed.run.k,
        max_steps_default=parsed.run.max_steps_default,
        scenarios_dir=root / parsed.run.scenarios_dir,
        configs_dir=root / parsed.run.configs_dir,
    )


def import_factory(spec: str, root: Path | None = None) -> Callable[..., Any]:
    """Import ``"package.module:function"``.

    If ``root`` is given, it is put on ``sys.path`` first, so an adapter module next to
    ``probelauf.toml`` can be referenced without installing it.
    """
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ConfigError(f"invalid factory {spec!r}, expected 'module:function'")
    if root is not None and str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        raise ConfigError(f"cannot import module {module_name!r} for factory {spec!r}: {e}") from e
    try:
        factory = getattr(module, attr)
    except AttributeError as e:
        raise ConfigError(f"module {module_name!r} has no attribute {attr!r}") from e
    if not callable(factory):
        raise ConfigError(f"factory {spec!r} is not callable")
    return factory


def load_agent_config(project: Project, name: str) -> AgentConfig:
    """Load ``<configs_dir>/<name>.yaml``. The content is opaque to Probelauf."""
    if not _CONFIG_NAME.match(name):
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
    return AgentConfig(name=name, data=data, sha256=_hash(data))


def _hash(data: dict[str, Any]) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
