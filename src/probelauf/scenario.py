"""Scenario model: start state + user goal + expected end state."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

Scalar = str | int | float | bool | None
Fact = bool | int | float | str | list[str] | list[int | float]

_ID_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class ScenarioError(ValueError):
    """A scenario file could not be loaded or is invalid."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UserSpec(_Model):
    opening_message: str = Field(min_length=1)
    goal: str = Field(min_length=1)


class StatePredicate(_Model):
    """One expectation on the end state.

    With ``equals``: exactly one row in ``table`` matches ``where`` and has these values.
    With ``absent: true``: no row in ``table`` matches ``where``.
    """

    table: str
    where: dict[str, Scalar]
    equals: dict[str, Scalar] | None = None
    absent: bool = False

    @model_validator(mode="after")
    def _exactly_one_mode(self) -> Self:
        if (self.equals is None) == (not self.absent):
            raise ValueError("set exactly one of `equals` or `absent: true`")
        return self


class Expected(_Model):
    answer_facts: dict[str, Fact] | None = None
    state_unchanged: bool = False
    end_state: list[StatePredicate] | None = None
    tools_forbidden: list[str] = []
    max_steps: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.state_unchanged and self.end_state:
            raise ValueError("`state_unchanged` and `end_state` are mutually exclusive")
        if not (self.answer_facts or self.state_unchanged or self.end_state):
            raise ValueError(
                "a scenario needs at least one of `answer_facts`, `state_unchanged`, `end_state`"
            )
        return self


class Scenario(_Model):
    id: str = Field(pattern=_ID_PATTERN)
    version: int = Field(ge=1)
    clock: AwareDatetime
    user: UserSpec
    fixtures: dict[str, list[dict[str, Any]]] = {}
    expected: Expected


class _Loader(yaml.SafeLoader):
    """SafeLoader that keeps dates and timestamps as strings.

    Otherwise ``2026-07-20`` in fixtures becomes a ``date`` object, and fixtures would hold
    a mix of types depending on how a value happens to be written.
    """


_Loader.yaml_implicit_resolvers = {
    key: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load_scenario(path: str | Path) -> Scenario:
    path = Path(path)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
    except (OSError, yaml.YAMLError) as e:
        raise ScenarioError(f"{path}: {e}") from e
    if not isinstance(data, dict):
        raise ScenarioError(f"{path}: expected a mapping at the top level")
    try:
        return Scenario.model_validate(data)
    except ValidationError as e:
        raise ScenarioError(f"{path}: {e}") from e


def load_scenarios(directory: str | Path) -> list[Scenario]:
    """Load all ``*.yaml`` / ``*.yml`` files in ``directory`` (not recursive), sorted by id."""
    directory = Path(directory)
    if not directory.is_dir():
        raise ScenarioError(f"{directory}: not a directory")
    seen: dict[str, Path] = {}
    scenarios: list[Scenario] = []
    for path in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
        scenario = load_scenario(path)
        if scenario.id in seen:
            raise ScenarioError(
                f"{path}: duplicate scenario id {scenario.id!r} (also in {seen[scenario.id]})"
            )
        seen[scenario.id] = path
        scenarios.append(scenario)
    return sorted(scenarios, key=lambda s: s.id)


def content_hash(scenario: Scenario) -> str:
    """sha256 over the canonical JSON of the scenario's content.

    Comments, key order and formatting in the YAML don't affect it. Fields left at their
    default are excluded, so writing a default explicitly or omitting it hashes the same.
    """
    data = scenario.model_dump(mode="json", exclude_defaults=True)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
