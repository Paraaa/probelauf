"""Check a project without running it: scenarios, configs, adapters, drafts and benchmarks."""

from dataclasses import dataclass, field
from pathlib import Path

from probelauf.core.adapters import DraftingEnvironment
from probelauf.core.constants import INACTION_WARNING
from probelauf.core.scenario import Scenario, read_scenarios
from probelauf.drafting.exceptions import TraceError
from probelauf.drafting.review import list_drafts
from probelauf.drafting.trace import JsonTraceSource, read_trace_file
from probelauf.drafting.truth import check_history_calls
from probelauf.project.config import Project, import_factory, load_agent_config
from probelauf.project.constants import PROJECT_DIR
from probelauf.project.exceptions import ConfigError, StoreError
from probelauf.project.store import list_benchmarks, load_benchmark
from probelauf.running.run import running_environment


@dataclass(frozen=True)
class ProjectValidation:
    """What :func:`validate_project` found.

    Attributes:
        scenarios (int): Scenario files that loaded, duplicates included.
        configs (int): Agent configs found.
        benchmarks (int): Released benchmarks found.
        errors (list[str]): Problems that make the project unusable, one line each.
        warnings (list[str]): Problems that don't block a run, one line each.
    """

    scenarios: int
    configs: int
    benchmarks: int
    errors: list[str] = field(default_factory=list[str])
    warnings: list[str] = field(default_factory=list[str])

    @property
    def ok(self) -> bool:
        """bool: No errors were found."""
        return not self.errors


def validate_project(project: Project, *, env: bool = False) -> ProjectValidation:
    """Check everything in a project that can be checked without a model.

    Errors: invalid or duplicate scenarios, invalid agent configs, adapter factories that
    can't be imported, a ``[draft] policy_config`` that isn't a config, and a
    ``[draft] traces_dir`` that is missing or holds invalid traces. Warnings: drafts
    that don't load, and benchmarks that no longer match their scenarios.

    Args:
        project (Project): From :func:`~probelauf.project.config.load_project`.
        env (bool): Also start the environment and re-run the tool calls in each
            scenario's history against its fixtures, see
            :func:`~probelauf.drafting.truth.check_history_calls`.

    Returns:
        ProjectValidation: The counts, errors and warnings.

    Raises:
        RunError: ``env`` is set and the environment setup failed.
        ConfigError: ``env`` is set and the environment factory is invalid.
    """
    errors: list[str] = []
    warnings: list[str] = []

    files = read_scenarios(project.scenarios_dir)
    errors += files.errors
    loaded = files.loaded

    configs = sorted(
        {p.stem for ext in ("yaml", "yml") for p in project.configs_dir.glob(f"*.{ext}")}
    )
    for name in configs:
        try:
            load_agent_config(project, name)
        except ConfigError as e:
            errors.append(str(e))

    specs = [project.environment_factory, project.agent_factory]
    if project.trace_source_factory is not None:
        specs.append(project.trace_source_factory)
    for spec in specs:
        try:
            import_factory(spec, project.root)
        except ConfigError as e:
            errors.append(f"{PROJECT_DIR}/probelauf.toml: {e}")

    if project.draft.policy_config is not None and project.draft.policy_config not in configs:
        errors.append(
            f"{PROJECT_DIR}/probelauf.toml: [draft] policy_config "
            f"{project.draft.policy_config!r} is not a config in {project.configs_dir}"
        )
    if project.draft.traces_dir is not None:
        errors += _check_trace_files(JsonTraceSource(project.draft.traces_dir))
    warnings += [f"{path.name}: {INACTION_WARNING}" for path, s in loaded if s.passes_inaction]
    warnings += [
        f"draft {draft.path} doesn't load; fix or reject it"
        for draft in list_drafts(project)
        if not draft.valid
    ]

    benchmarks = list_benchmarks(project)
    for name in benchmarks:
        try:
            load_benchmark(project, name)
        except StoreError as e:
            warnings.append(f"{e} (it can no longer be run)")

    if env:
        errors += _check_histories(project, loaded, warnings)
    return ProjectValidation(
        scenarios=len(loaded),
        configs=len(configs),
        benchmarks=len(benchmarks),
        errors=errors,
        warnings=warnings,
    )


def _check_histories(
    project: Project, scenarios: list[tuple[Path, Scenario]], warnings: list[str]
) -> list[str]:
    """Run :func:`~probelauf.drafting.truth.check_history_calls` where the history has calls."""
    with_calls = [(p, s) for p, s in scenarios if any(m.tool_calls for m in s.user.history)]
    if not with_calls:
        return []
    environment = project.make_environment()
    if not isinstance(environment, DraftingEnvironment):
        return [
            f"--env needs describe() and call_tool() (DraftingEnvironment), but "
            f"{project.environment_factory} returned {type(environment).__name__}"
        ]
    errors: list[str] = []
    with running_environment(environment, warnings.append):
        for path, scenario in with_calls:
            try:
                problems = check_history_calls(environment, scenario)
            except Exception as e:
                problems = [f"history can't be checked: {type(e).__name__}: {e}"]
            errors += [f"{path}: {line}" for line in problems]
    return errors


def _check_trace_files(source: JsonTraceSource) -> list[str]:
    """Read every trace file and return one error per file that isn't a valid trace."""
    try:
        files = source.files()
    except TraceError as e:
        return [f"{PROJECT_DIR}/probelauf.toml: [draft] {e}"]
    errors: list[str] = []
    for path in files:
        try:
            read_trace_file(path)
        except TraceError as e:
            errors.append(str(e))
    return errors
