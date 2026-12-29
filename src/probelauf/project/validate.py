"""Check a project without running it: scenarios, configs, adapters, drafts and benchmarks."""

from pathlib import Path

from probelauf._model import Model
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
from probelauf.running.exceptions import SetupError
from probelauf.running.run import running_environment


class ProjectValidation(Model):
    """What :func:`validate_project` found, as ``probelauf validate`` prints it.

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
    errors: list[str] = []
    warnings: list[str] = []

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
        env (bool): Also start the environment, call
            :meth:`~probelauf.core.adapters.DraftingEnvironment.describe` and re-run the tool
            calls in each scenario's history against its fixtures, see
            :func:`~probelauf.drafting.truth.check_history_calls`. An environment that can't
            be created or started, or whose ``describe()`` raises, is an error. One without
            ``describe()`` and ``call_tool()`` is a warning, or an error if a history has
            tool calls. Without such calls, ``call_tool()`` is never called.

    Returns:
        ProjectValidation: The counts, errors and warnings.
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
        env_errors, env_warnings = _check_environment(project, loaded)
        errors += [e for e in env_errors if e not in errors]  # a bad factory is already listed
        warnings += env_warnings
    return ProjectValidation(
        scenarios=len(loaded),
        configs=len(configs),
        benchmarks=len(benchmarks),
        errors=errors,
        warnings=warnings,
    )


def _check_environment(
    project: Project, scenarios: list[tuple[Path, Scenario]]
) -> tuple[list[str], list[str]]:
    """Start the environment, describe it and re-run history calls; return errors and warnings."""
    errors: list[str] = []
    warnings: list[str] = []
    with_calls = [(p, s) for p, s in scenarios if any(m.tool_calls for m in s.user.history)]
    try:
        environment = project.make_environment()
        with running_environment(environment, lambda notice: warnings.append(notice.message)):
            if isinstance(environment, DraftingEnvironment):
                errors += _check_drafting_environment(environment, with_calls)
            else:
                missing = (
                    f"{project.environment_factory} returned {type(environment).__name__} without "
                    "describe() and call_tool() (DraftingEnvironment)"
                )
                if with_calls:
                    errors.append(f"{missing}, so --env can't check the tool calls in histories")
                else:
                    warnings.append(f"{missing}, so --env only checked that it starts")
    except ConfigError as e:
        errors.append(f"{PROJECT_DIR}/probelauf.toml: {e}")
    except SetupError as e:
        errors.append(str(e))
    return errors, warnings


def _check_drafting_environment(
    environment: DraftingEnvironment, with_calls: list[tuple[Path, Scenario]]
) -> list[str]:
    """Call ``describe()``, then :func:`~probelauf.drafting.truth.check_history_calls`."""
    try:
        environment.describe()
    except Exception as e:
        return [f"environment describe() failed: {type(e).__name__}: {e}"]
    errors: list[str] = []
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
