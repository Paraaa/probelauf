"""Files on disk: immutable benchmark releases and run results.

Layout inside ``.probelauf/``::

    benchmarks/<name>.json              release manifest (committed)
    runs/<run-id>/run.json              run metadata: the three axes, k, timestamps
    runs/<run-id>/results.json          every :class:`Result`, one per scenario and repeat
    runs/<run-id>/transcripts/*.json    one :class:`Transcript` per scenario and repeat
"""

import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version as _package_version
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, TypeAdapter, ValidationError

from probelauf._model import Model
from probelauf.core.adapters import Snapshot, Usage
from probelauf.core.constants import INACTION_WARNING
from probelauf.core.scenario import (
    HistoryMessage,
    Scenario,
    content_hash,
    load_scenarios,
    read_scenarios,
)
from probelauf.core.split import Split
from probelauf.core.toolcall import ToolCall
from probelauf.project.config import AgentConfig, Project
from probelauf.project.constants import DRAFT, NAME_PATTERN
from probelauf.project.exceptions import StoreError

Status = Literal["pass", "fail", "error"]
"""Outcome of one scenario repeat.

``error`` means an :class:`~probelauf.running.exceptions.AttemptError` ended the attempt; its
class is in :attr:`Result.error_type`. Errors never count as agent failures.
"""


# --- benchmarks ------------------------------------------------------------------------


class ScenarioRef(Model):
    """One scenario in a release, pinned by version and content hash.

    Attributes:
        id (str): :attr:`~probelauf.core.scenario.Scenario.id`.
        version (int): :attr:`~probelauf.core.scenario.Scenario.version` at release time.
        sha256 (str): :func:`~probelauf.core.scenario.content_hash` at release time.
    """

    id: str
    version: int
    sha256: str


class Manifest(Model):
    """A released benchmark, stored as ``.probelauf/benchmarks/<name>.json``.

    Attributes:
        name (str): Benchmark name, e.g. ``"v1"``.
        created_at (datetime): Release time, UTC.
        released_against_environment (str): Environment version at release time.
            Informational only; never enforced.
        scenarios (list[ScenarioRef]): The pinned scenarios, sorted by id.
    """

    name: str
    created_at: AwareDatetime
    released_against_environment: str
    scenarios: list[ScenarioRef]


def release(project: Project, name: str, env_version: str) -> Manifest:
    """Freeze every scenario in the scenarios directory as a new benchmark.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.scenarios_dir` and
            :attr:`~probelauf.project.config.Project.benchmarks_dir`.
        name (str): Benchmark name. ``"draft"`` is reserved.
        env_version (str): From :meth:`~probelauf.core.adapters.Environment.version`.

    Returns:
        Manifest: The written :class:`Manifest`.

    Raises:
        StoreError: The name is invalid or already released, there are no scenarios, or a
            scenario :attr:`~probelauf.core.scenario.Scenario.passes_inaction`.
        ScenarioError: A scenario file is invalid.
    """
    _check_name(name, "benchmark")
    if name == DRAFT:
        raise StoreError(f"{DRAFT!r} is reserved for runs over unreleased scenarios")
    scenarios = load_scenarios(project.scenarios_dir)
    if not scenarios:
        raise StoreError(f"no scenarios in {project.scenarios_dir}")
    weak = [s.id for s in scenarios if s.passes_inaction]
    if weak:
        raise StoreError(f"can't release {name!r}: {', '.join(weak)}: {INACTION_WARNING}")
    manifest = Manifest(
        name=name,
        created_at=datetime.now(UTC),
        released_against_environment=env_version,
        scenarios=[
            ScenarioRef(id=s.id, version=s.version, sha256=content_hash(s)) for s in scenarios
        ],
    )
    path = _manifest_path(project, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(manifest.model_dump_json(indent=2) + "\n")
    except FileExistsError:
        raise StoreError(f"benchmark {name!r} is already released ({path})") from None
    return manifest


def load_manifest(project: Project, name: str) -> Manifest:
    """Read a release manifest.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.benchmarks_dir`.
        name (str): Benchmark name.

    Returns:
        Manifest: The parsed :class:`Manifest`.

    Raises:
        StoreError: The benchmark doesn't exist or its manifest is invalid.
    """
    _check_name(name, "benchmark")
    path = _manifest_path(project, name)
    if not path.is_file():
        raise StoreError(f"benchmark {name!r} not found in {project.benchmarks_dir}")
    return _read_model(Manifest, path)


def list_benchmarks(project: Project) -> list[str]:
    """Return the names of all released benchmarks.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.benchmarks_dir`.

    Returns:
        list[str]: Benchmark names, sorted.
    """
    if not project.benchmarks_dir.is_dir():
        return []
    return sorted(p.stem for p in project.benchmarks_dir.glob("*.json"))


def load_benchmark(project: Project, name: str) -> list[Scenario]:
    """Load the scenarios of a released benchmark, exactly as released.

    Scenarios that aren't in the manifest are ignored, and so are invalid scenario files,
    unless a scenario of the benchmark can't be found.

    Args:
        project (Project): Provides the scenarios and benchmarks directories.
        name (str): Benchmark name.

    Returns:
        list[Scenario]: The scenarios, in manifest order.

    Raises:
        StoreError: The benchmark doesn't exist, or a scenario is missing, was edited
            without a version bump, or was bumped after the release.
    """
    manifest = load_manifest(project, name)
    files = read_scenarios(project.scenarios_dir)
    if files.duplicates:
        raise StoreError(files.duplicates[0])
    available = files.by_id
    broken = [e.splitlines()[0] for e in files.invalid]
    scenarios: list[Scenario] = []
    for ref in manifest.scenarios:
        scenario = available.get(ref.id)
        if scenario is None:
            hint = f"; unreadable scenario files: {'; '.join(broken)}" if broken else ""
            raise StoreError(f"benchmark {name!r}: scenario {ref.id!r} not found{hint}")
        if scenario.version != ref.version:
            raise StoreError(
                f"benchmark {name!r}: scenario {ref.id!r} is version {scenario.version}, "
                f"released as {ref.version}: version bumped — release a new benchmark"
            )
        if content_hash(scenario) != ref.sha256:
            raise StoreError(
                f"benchmark {name!r}: scenario {ref.id!r} version {ref.version}: "
                "content changed without a version bump"
            )
        scenarios.append(scenario)
    return scenarios


def _manifest_path(project: Project, name: str) -> Path:
    return project.benchmarks_dir / f"{name}.json"


# --- runs ------------------------------------------------------------------------------


class ConfigRef(Model):
    """The agent config a run used.

    Attributes:
        name (str): :attr:`~probelauf.project.config.AgentConfig.name`.
        sha256 (str): :attr:`~probelauf.project.config.AgentConfig.sha256`.
    """

    name: str
    sha256: str


class RunInfo(Model):
    """Run metadata, stored as ``run.json``.

    Attributes:
        run_id (str): ``YYYYMMDD-HHMMSS-<config>-<4 hex>``, UTC.
        benchmark (str): Benchmark name, or :data:`~probelauf.project.constants.DRAFT`.
        config (ConfigRef): The agent config, see :class:`ConfigRef`.
        environment_version (str): From :meth:`~probelauf.core.adapters.Environment.version`.
        k (int): Repeats per scenario.
        started_at (datetime): Start time, UTC.
        finished_at (datetime | None): End time, ``None`` while running or after a crash.
        interrupted (bool): The run was stopped early, e.g. by Ctrl-C.
        probelauf_version (str): Version of Probelauf that ran it.
        extractor_model (str | None): Fact extraction model, if any scenario needed one.
        split (Split | None): The set the run was limited to, see :mod:`probelauf.core.split`;
            ``None`` for a run over every scenario.
    """

    run_id: str
    benchmark: str
    config: ConfigRef
    environment_version: str
    k: int = Field(ge=1)
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None
    interrupted: bool = False
    probelauf_version: str
    extractor_model: str | None = None
    split: Split | None = None

    @property
    def complete(self) -> bool:
        """bool: The run finished without being interrupted."""
        return self.finished_at is not None and not self.interrupted


class CheckData(Model):
    """Structured details of a check, beyond its text detail.

    Attributes:
        extracted (dict[str, JsonValue] | None): What the fact extractor read from the
            reply, for ``answer_facts``. The runner copies it into the transcript.
    """

    extracted: dict[str, JsonValue] | None = None


class Check(Model):
    """One grading check of one result.

    Attributes:
        name (str): Check name, e.g. ``"tools_forbidden"``.
        passed (bool): Whether the check passed.
        detail (str | None): Why it failed, or what was compared.
        data (CheckData | None): Structured details, see :class:`CheckData`.
    """

    name: str
    passed: bool
    detail: str | None = None
    data: CheckData | None = None


class Result(Model):
    """The outcome of one scenario repeat, one entry in ``results.json``.

    Attributes:
        scenario_id (str): :attr:`~probelauf.core.scenario.Scenario.id`.
        scenario_version (int): :attr:`~probelauf.core.scenario.Scenario.version`.
        repeat (int): 1-based repeat number.
        status (Status): See :data:`Status`.
        checks (list[Check]): Every :class:`Check`, empty for errors.
        error (str | None): Error message for ``error`` results.
        error_type (str | None): Name of the
            :class:`~probelauf.running.exceptions.AttemptError` subclass behind the error, e.g.
            ``AgentError``. ``None`` for results without an error, and in results written
            before it was recorded.
        duration_s (float): Wall time of the repeat in seconds.
        steps (int | None): Tool calls the agent made, ``None`` if it didn't reply.
        usage (Usage | None): Tokens, model calls and cost, if the adapter reported them.
    """

    scenario_id: str
    scenario_version: int
    repeat: int = Field(ge=1)
    status: Status
    checks: list[Check] = []
    error: str | None = None
    error_type: str | None = None
    duration_s: float = Field(ge=0)
    steps: int | None = Field(default=None, ge=0)
    usage: Usage | None = None

    @property
    def error_label(self) -> str | None:
        """The error as ``"<error_type>: <error>"``, or the message alone if the type is unknown."""
        if self.error is None:
            return None
        return f"{self.error_type}: {self.error}" if self.error_type else self.error


class Transcript(Model):
    """Everything that happened in one scenario repeat, for debugging and review.

    Attributes:
        scenario_id (str): :attr:`~probelauf.core.scenario.Scenario.id`.
        repeat (int): 1-based repeat number.
        history (list[HistoryMessage]): The conversation before the message under test.
        opening_message (str): The message sent to the agent.
        reply (str | None): The agent's reply, ``None`` if it failed.
        tool_calls (list[ToolCall]): Every tool call of the turn, in order.
        snapshot_before (Snapshot | None): State after reset.
        snapshot_after (Snapshot | None): State after the agent's turn.
        extracted_facts (dict[str, Any] | None): What the fact extractor read from the
            reply, for scenarios with ``answer_facts``.
    """

    scenario_id: str
    repeat: int = Field(ge=1)
    history: list[HistoryMessage] = []
    opening_message: str
    reply: str | None = None
    tool_calls: list[ToolCall] = []
    snapshot_before: Snapshot | None = None
    snapshot_after: Snapshot | None = None
    extracted_facts: dict[str, Any] | None = None


@dataclass(frozen=True)
class Run:
    """A run loaded from disk.

    Attributes:
        info (RunInfo): The run's metadata.
        results (list[Result]): Every :class:`Result`, in write order.
        path (Path): The run directory.
    """

    info: RunInfo
    results: list[Result]
    path: Path


class RunWriter:
    """Create a run directory and record results as they come in.

    Use it as a context manager: leaving the block closes the run, and a
    :exc:`KeyboardInterrupt` inside it marks the run as interrupted. Results already written
    stay on disk either way.

    Attributes:
        info (RunInfo): The run's current metadata.
        path (Path): The run directory.
    """

    def __init__(
        self,
        runs_dir: Path,
        benchmark: str,
        config: AgentConfig,
        environment_version: str,
        k: int,
        extractor_model: str | None = None,
        split: Split | None = None,
    ) -> None:
        """Create ``<runs_dir>/<run-id>/`` and write ``run.json``.

        Args:
            runs_dir (Path): Parent of the run directory, usually
                :attr:`~probelauf.project.config.Project.runs_dir`.
            benchmark (str): Benchmark name, or :data:`~probelauf.project.constants.DRAFT`.
            config (AgentConfig): From :func:`~probelauf.project.config.load_agent_config`.
            environment_version (str): From :meth:`~probelauf.core.adapters.Environment.version`.
            k (int): Repeats per scenario.
            extractor_model (str | None): Fact extraction model, if any.
            split (Split | None): The set the run is limited to, if any.
        """
        started_at = datetime.now(UTC)
        run_id = f"{started_at:%Y%m%d-%H%M%S}-{config.name}-{secrets.token_hex(2)}"
        self.path = runs_dir / run_id
        (self.path / "transcripts").mkdir(parents=True)
        self.info = RunInfo(
            run_id=run_id,
            benchmark=benchmark,
            config=ConfigRef(name=config.name, sha256=config.sha256),
            environment_version=environment_version,
            k=k,
            started_at=started_at,
            probelauf_version=_package_version("probelauf"),
            extractor_model=extractor_model,
            split=split,
        )
        self._results: list[Result] = []
        self._write_info()
        self._write_results()
        self._closed = False

    @property
    def run_id(self) -> str:
        """str: The run id, also the directory name."""
        return self.info.run_id

    def write(self, result: Result, transcript: Transcript | None = None) -> None:
        """Add a result to ``results.json`` and save its transcript.

        ``results.json`` is rewritten atomically each time, so it stays valid if the run
        crashes.

        Args:
            result (Result): The outcome.
            transcript (Transcript | None): What happened, saved as
                ``transcripts/<scenario-id>-<repeat>.json``.

        Raises:
            StoreError: The run is already closed.
        """
        if self._closed:
            raise StoreError(f"run {self.run_id} is closed")
        self._results.append(result)
        self._write_results()
        if transcript is not None:
            name = f"{transcript.scenario_id}-{transcript.repeat}.json"
            _write_atomic(self.path / "transcripts" / name, transcript.model_dump_json(indent=2))

    def close(self, interrupted: bool = False) -> RunInfo:
        """Record the end time. Calling it again does nothing.

        Args:
            interrupted (bool): The run was stopped early.

        Returns:
            RunInfo: The final metadata.
        """
        if not self._closed:
            self.info = self.info.model_copy(
                update={"finished_at": datetime.now(UTC), "interrupted": interrupted}
            )
            self._write_info()
            self._closed = True
        return self.info

    def __enter__(self) -> Self:
        """Return the writer; it closes when the ``with`` block ends."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the run, as interrupted if the block ended with :exc:`KeyboardInterrupt`."""
        self.close(interrupted=exc_type is not None and issubclass(exc_type, KeyboardInterrupt))

    def _write_info(self) -> None:
        _write_atomic(self.path / "run.json", self.info.model_dump_json(indent=2))

    def _write_results(self) -> None:
        _write_atomic(
            self.path / "results.json", _RESULTS.dump_json(self._results, indent=2).decode()
        )


def load_run(project: Project, run_id: str) -> Run:
    """Load a run's metadata and results.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.runs_dir`.
        run_id (str): The run id.

    Returns:
        Run: The :class:`Run`.

    Raises:
        StoreError: The run doesn't exist or its files are invalid.
    """
    _check_name(run_id, "run id")
    path = project.runs_dir / run_id
    if not (path / "run.json").is_file():
        raise StoreError(f"run {run_id!r} not found in {project.runs_dir}")
    info = _read_model(RunInfo, path / "run.json")
    results_file = path / "results.json"
    results: list[Result] = []
    if results_file.is_file():
        try:
            results = _RESULTS.validate_json(results_file.read_text(encoding="utf-8"))
        except ValidationError as e:
            raise StoreError(f"{results_file}: {e}") from e
    return Run(info=info, results=results, path=path)


def load_transcript(project: Project, run_id: str, scenario_id: str, repeat: int) -> Transcript:
    """Load one transcript of a run.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.runs_dir`.
        run_id (str): The run id.
        scenario_id (str): The scenario id.
        repeat (int): 1-based repeat number.

    Returns:
        Transcript: The :class:`Transcript`.

    Raises:
        StoreError: The transcript doesn't exist or is invalid.
    """
    _check_name(run_id, "run id")
    path = project.runs_dir / run_id / "transcripts" / f"{scenario_id}-{repeat}.json"
    if not path.is_file():
        raise StoreError(f"no transcript for {scenario_id} #{repeat} in run {run_id!r}")
    return _read_model(Transcript, path)


def list_runs(project: Project) -> list[RunInfo]:
    """Return the metadata of all runs, oldest first.

    Run directories without a readable ``run.json`` are skipped.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.runs_dir`.

    Returns:
        list[RunInfo]: Sorted by start time, then run id.
    """
    if not project.runs_dir.is_dir():
        return []
    infos: list[RunInfo] = []
    for path in project.runs_dir.iterdir():
        try:
            infos.append(_read_model(RunInfo, path / "run.json"))
        except StoreError:
            continue
    return sorted(infos, key=lambda i: (i.started_at, i.run_id))


def resolve_run(project: Project, ref: str) -> Run:
    """Load a run by id, or the latest complete run for ``config@benchmark``.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.runs_dir`.
        ref (str): A run id, or ``<config>@<benchmark>`` for that pair's newest complete run,
            see :func:`latest_run`.

    Returns:
        Run: The loaded :class:`Run`.

    Raises:
        StoreError: The run doesn't exist, or there's no complete run for the pair.
    """
    if "@" in ref:
        config, _, benchmark = ref.partition("@")
        info = latest_run(project, config, benchmark)
        if info is None:
            raise StoreError(f"no complete run of config {config!r} on benchmark {benchmark!r}")
        return load_run(project, info.run_id)
    return load_run(project, ref)


def latest_run(project: Project, config: str, benchmark: str) -> RunInfo | None:
    """Return the newest complete run of a config on a benchmark.

    Runs that are still going, crashed or were interrupted are skipped, so a partial run
    never becomes a baseline. So are runs limited to the training or test set.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.Project.runs_dir`.
        config (str): Agent config name.
        benchmark (str): Benchmark name, or :data:`~probelauf.project.constants.DRAFT`.

    Returns:
        RunInfo | None: The newest matching :class:`RunInfo`, or ``None``.
    """
    matching = [
        i
        for i in list_runs(project)
        if i.config.name == config and i.benchmark == benchmark and i.complete and i.split is None
    ]
    return matching[-1] if matching else None


# --- helpers ---------------------------------------------------------------------------


_RESULTS = TypeAdapter(list[Result])


def _write_atomic(path: Path, text: str) -> None:
    """Write via a temp file and rename, so readers never see a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _check_name(name: str, what: str) -> None:
    if not NAME_PATTERN.fullmatch(name):
        raise StoreError(f"invalid {what} {name!r}")


def _read_model[M: BaseModel](model: type[M], path: Path) -> M:
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, json.JSONDecodeError) as e:
        raise StoreError(f"{path}: {e}") from e
