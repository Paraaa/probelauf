"""Scenario model: start state + user goal + expected end state."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import AwareDatetime, Field, ValidationError, field_validator, model_validator

from probelauf._model import Model
from probelauf.core.constants import SCENARIO_ID_MAX_LENGTH, SCENARIO_ID_PATTERN, YAML_LINE_BREAKS
from probelauf.core.exceptions import ScenarioError
from probelauf.core.toolcall import ToolArgs, ToolCall
from probelauf.core.values import values_equal

Scalar = str | int | float | bool | None
"""A single column value in a :class:`StatePredicate`."""

Fact = bool | int | float | str | list[str] | list[int | float]
"""A value in :attr:`Expected.answer_facts`."""

Row = dict[str, Any]
"""One table row: column name to value. The columns depend on the system under test."""

Fixtures = dict[str, list[Row]]
"""Table name to rows, as in :attr:`Scenario.fixtures`."""


class HistoryMessage(Model):
    """One earlier message of the conversation.

    Attributes:
        role (Literal["user", "assistant"]): Who wrote it.
        content (str): The message text.
        tool_calls (list[ToolCall]): Tool calls the agent made before this message, in
            order. Assistant messages only.
    """

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)
    tool_calls: list[ToolCall] = []

    @field_validator("tool_calls")
    @classmethod
    def _tool_names_not_empty(cls, calls: list[ToolCall]) -> list[ToolCall]:
        if any(not c.name for c in calls):
            raise ValueError("every tool call needs a name")
        return calls

    @model_validator(mode="after")
    def _tool_calls_only_for_assistant(self) -> Self:
        if self.tool_calls and self.role != "assistant":
            raise ValueError("tool_calls are only allowed on assistant messages")
        return self


class UserSpec(Model):
    """The simulated user's side of a scenario.

    Attributes:
        history (list[HistoryMessage]): The conversation before the turn under test. It
            starts with a user message, alternates and ends with an assistant message.
            Assistant messages may carry the tool calls behind them. The fixtures hold the
            world state at this point.
        opening_message (str): The message under test, sent to the agent via
            :meth:`~probelauf.core.adapters.AgentUnderTest.send`.
        goal (str): What the user wants to achieve. Documentation for scenario authors only.
    """

    history: list[HistoryMessage] = []
    opening_message: str = Field(min_length=1)
    goal: str = Field(min_length=1)

    @model_validator(mode="after")
    def _history_alternates(self) -> Self:
        for i, message in enumerate(self.history):
            expected = "user" if i % 2 == 0 else "assistant"
            if message.role != expected:
                raise ValueError(
                    f"history[{i}] must have role {expected!r}: the history starts with a user "
                    "message and alternates"
                )
        if self.history and self.history[-1].role != "assistant":
            raise ValueError("history must end with an assistant message")
        return self


class StatePredicate(Model):
    """One expectation on the end state.

    With ``equals``: exactly one row in ``table`` matches ``where`` and has these values.
    With ``absent: true``: no row in ``table`` matches ``where``.

    Attributes:
        table (str): Table name in the :data:`~probelauf.core.adapters.Snapshot`.
        where (dict[str, Scalar]): Column values that select the rows.
        equals (dict[str, Scalar] | None): Values the single matching row must have.
        absent (bool): Require that no row matches ``where``.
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

    def matching(self, rows: list[Row]) -> list[Row]:
        """Return the rows that match :attr:`where`.

        Args:
            rows (list[Row]): The rows of :attr:`table`.

        Returns:
            list[Row]: The matching rows, in order.
        """
        return [
            r for r in rows if all(c in r and values_equal(r[c], v) for c, v in self.where.items())
        ]

    def holds(self, state: Fixtures) -> bool:
        """Check the predicate against a state, e.g. a snapshot or a scenario's fixtures.

        Args:
            state (Fixtures): Table name to rows.

        Returns:
            bool: Whether it holds. A missing table has no rows.
        """
        rows = self.matching(state.get(self.table, []))
        if self.absent:
            return not rows
        assert self.equals is not None
        return len(rows) == 1 and all(
            c in rows[0] and values_equal(rows[0][c], v) for c, v in self.equals.items()
        )


class Expected(Model):
    """The expected outcome of a scenario. All set checks must pass.

    Attributes:
        answer_facts (dict[str, Fact] | None): Facts the final reply must state.
        state_unchanged (bool): The snapshot after the run must equal the seeded state.
        end_state (list[StatePredicate] | None): Predicates on the snapshot after the run,
            see :class:`StatePredicate`. Mutually exclusive with ``state_unchanged``.
        tools_forbidden (list[str]): Tool names the agent must not call.
        max_steps (int | None): Maximum number of tool calls, see
            :attr:`~probelauf.core.adapters.AgentTurn.steps`.
    """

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


class ReferenceCall(Model):
    """One tool call of a scenario's reference solution.

    Attributes:
        name (str): Tool name.
        args (ToolArgs): Arguments, as the tool expects them.
        expect_error (bool): The call is supposed to fail, e.g. for an unknown id in an
            error-handling scenario.
    """

    name: str = Field(min_length=1)
    args: ToolArgs = {}
    expect_error: bool = False


class Origin(Model):
    """Where a scenario came from. Ignored by grading.

    Attributes:
        source_traces (list[str]): Ids of the traces it was drafted from.
        cut_turn (int | None): Index in the source trace's turns of the assistant turn under
            test; the turns before it became :attr:`UserSpec.history`.
        reference_calls (list[ReferenceCall]): The correct tool calls per policy. Running
            them against the fixtures reproduces the expected outcome.
    """

    source_traces: list[str] = []
    cut_turn: int | None = Field(default=None, ge=0)
    reference_calls: list[ReferenceCall] = []


class Scenario(Model):
    """A start state plus a user goal plus the expected end state.

    Attributes:
        id (str): Stable kebab-case id, unchanged across benchmark versions. At most
            :data:`~probelauf.core.constants.SCENARIO_ID_MAX_LENGTH` characters.
        version (int): Bumped whenever the scenario's content changes.
        clock (datetime): Frozen "now" for the run. Must be timezone-aware.
        user (UserSpec): The user's opening message and goal, see :class:`UserSpec`.
        fixtures (Fixtures): Table name to rows, seeded by
            :meth:`~probelauf.core.adapters.Environment.reset`.
        expected (Expected): The checks a run must pass, see :class:`Expected`.
        origin (Origin | None): Provenance for drafted scenarios, see :class:`Origin`. Part
            of the content hash, but not of grading.
    """

    id: str = Field(pattern=SCENARIO_ID_PATTERN, max_length=SCENARIO_ID_MAX_LENGTH)
    version: int = Field(ge=1)
    clock: AwareDatetime
    user: UserSpec
    fixtures: Fixtures = {}
    expected: Expected
    origin: Origin | None = None

    @property
    def passes_inaction(self) -> bool:
        """bool: An agent that does nothing passes.

        True without ``answer_facts`` if every ``end_state`` predicate already holds on the
        fixtures, e.g. with only ``state_unchanged``, or with ``end_state`` guards alone: an
        agent that calls no tool passes ``state_unchanged``, ``tools_forbidden`` and
        ``max_steps``. Such a scenario loads, but ``validate`` and ``run`` warn about it and
        ``release`` refuses it, see :data:`~probelauf.core.constants.INACTION_WARNING`.
        """
        if self.expected.answer_facts:
            return False
        return all(p.holds(self.fixtures) for p in self.expected.end_state or [])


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
    """Load and validate one scenario YAML file.

    Args:
        path (str | Path): The YAML file.

    Returns:
        Scenario: The validated :class:`Scenario`.

    Raises:
        ScenarioError: The file can't be read, isn't valid YAML or fails validation.
    """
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


@dataclass(frozen=True)
class ScenarioFiles:
    """The scenario files of a directory, read by :func:`read_scenarios`.

    Attributes:
        paths (list[Path]): Every ``*.yaml`` and ``*.yml`` file, sorted, loadable or not.
        loaded (list[tuple[Path, Scenario]]): Every file that loads, in file order, with
            its scenario. If two files share an id, only the first is here.
        invalid (list[str]): One message per file that doesn't load, in file order.
        duplicates (list[str]): One message per file that repeats an earlier file's id.
    """

    paths: list[Path]
    loaded: list[tuple[Path, Scenario]]
    invalid: list[str]
    duplicates: list[str]

    @property
    def errors(self) -> list[str]:
        """list[str]: :attr:`invalid`, then :attr:`duplicates`."""
        return [*self.invalid, *self.duplicates]

    @property
    def by_id(self) -> dict[str, Scenario]:
        """dict[str, Scenario]: The loaded scenarios by id."""
        return {s.id: s for _, s in self.loaded}


def read_scenarios(directory: str | Path) -> ScenarioFiles:
    """Read every scenario file in a directory, not recursively, collecting errors.

    A directory that doesn't exist has no scenario files. Use :func:`load_scenarios` to fail
    on the first error instead.

    Args:
        directory (str | Path): The scenarios directory.

    Returns:
        ScenarioFiles: The files, the scenarios that loaded and the errors.
    """
    directory = Path(directory)
    paths = sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")])
    seen: dict[str, Path] = {}
    loaded: list[tuple[Path, Scenario]] = []
    invalid: list[str] = []
    duplicates: list[str] = []
    for path in paths:
        try:
            scenario = load_scenario(path)
        except ScenarioError as e:
            invalid.append(str(e))
            continue
        if scenario.id in seen:
            duplicates.append(
                f"{path}: duplicate scenario id {scenario.id!r} (also in {seen[scenario.id]})"
            )
            continue
        seen[scenario.id] = path
        loaded.append((path, scenario))
    return ScenarioFiles(paths=paths, loaded=loaded, invalid=invalid, duplicates=duplicates)


def load_scenarios(directory: str | Path) -> list[Scenario]:
    """Load all ``*.yaml`` and ``*.yml`` files in a directory, not recursively.

    Args:
        directory (str | Path): The scenarios directory.

    Returns:
        list[Scenario]: The scenarios, sorted by :attr:`Scenario.id`.

    Raises:
        ScenarioError: ``directory`` isn't a directory, a file is invalid (see
            :func:`load_scenario`), or two files share an id.
    """
    directory = Path(directory)
    if not directory.is_dir():
        raise ScenarioError(f"{directory}: not a directory")
    files = read_scenarios(directory)
    if files.errors:
        raise ScenarioError(files.errors[0])
    return sorted((s for _, s in files.loaded), key=lambda s: s.id)


class _Dumper(yaml.SafeDumper):
    """SafeDumper that writes short mappings and lists of scalars in flow style."""


def _represent_dict(dumper: yaml.SafeDumper, data: dict[str, Any]) -> yaml.MappingNode:
    flat = data and all(v is None or isinstance(v, str | int | float | bool) for v in data.values())
    short = flat and sum(len(str(k)) + len(str(v)) + 4 for k, v in data.items()) <= 90
    return dumper.represent_mapping("tag:yaml.org,2002:map", data, flow_style=bool(short))


def _represent_list(dumper: yaml.SafeDumper, data: list[Any]) -> yaml.SequenceNode:
    flat = all(v is None or isinstance(v, str | int | float | bool) for v in data)
    short = flat and sum(len(str(v)) + 2 for v in data) <= 90
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=bool(short))


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    if any(c in data for c in YAML_LINE_BREAKS):
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style='"')
    return dumper.represent_str(data)


_Dumper.add_representer(dict, _represent_dict)
_Dumper.add_representer(list, _represent_list)
_Dumper.add_representer(str, _represent_str)


def dump_scenario(scenario: Scenario) -> str:
    """Render a scenario as YAML, the way it would be written by hand.

    Fields left at their default are omitted, and short rows are written on one line.
    :func:`load_scenario` reads the result back to an equal scenario.

    Args:
        scenario (Scenario): The scenario.

    Returns:
        str: The YAML text.
    """
    data = scenario.model_dump(mode="json", exclude_defaults=True)
    if "clock" in data:
        data["clock"] = data["clock"].replace("+00:00", "Z")
    return yaml.dump(
        data,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=100,
        default_flow_style=False,
    )


def content_hash(scenario: Scenario) -> str:
    """Hash the scenario's content as canonical JSON.

    Comments, key order and formatting in the YAML don't affect it. Fields left at their
    default are excluded, so writing a default explicitly or omitting it hashes the same.

    Args:
        scenario (Scenario): The scenario to hash.

    Returns:
        str: Hex-encoded sha256 digest.
    """
    data = scenario.model_dump(mode="json", exclude_defaults=True)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
