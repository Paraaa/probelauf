"""Command line interface.

Every command runs in the project found by searching upwards from the current directory for
``.probelauf/probelauf.toml``; ``--project PATH`` overrides that. ``.env`` is loaded from the
project root (the folder that contains ``.probelauf/``), then from the current directory.

Errors print one line and exit with ``1``, or with ``3`` (invalid) for ``gate``, so CI never
mistakes a broken setup for a review. ``--debug`` shows the traceback instead.
"""

import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import typer
from dotenv import find_dotenv, load_dotenv

from probelauf import __version__
from probelauf.comparing.compare import compare, gate, metrics
from probelauf.comparing.report import format_report
from probelauf.core.adapters import DraftingEnvironment
from probelauf.core.scenario import Scenario, ScenarioError, load_scenario
from probelauf.drafting.draft import DraftModel
from probelauf.drafting.pipeline import draft_traces
from probelauf.drafting.review import ReviewError, approve, list_drafts, reject
from probelauf.drafting.trace import TraceError
from probelauf.drafting.truth import check_history_calls
from probelauf.llm import JsonCompleter, LlmError
from probelauf.project.config import (
    PROJECT_DIR,
    ConfigError,
    Project,
    import_factory,
    load_agent_config,
    load_project,
)
from probelauf.project.store import (
    Result,
    Run,
    StoreError,
    latest_run,
    list_benchmarks,
    list_runs,
    load_benchmark,
    load_run,
    load_transcript,
    release,
)
from probelauf.running.extract import ExtractionError
from probelauf.running.grade import diff_snapshots
from probelauf.running.run import RunError, run

app = typer.Typer(
    help="Trial runs for your agents before they meet real users.", no_args_is_help=True
)

EXPECTED_ERRORS = (
    ConfigError,
    ScenarioError,
    StoreError,
    RunError,
    ExtractionError,
    TraceError,
    LlmError,
    ReviewError,
)
"""Errors shown as one line instead of a traceback."""


def _version_callback(value: bool) -> None:
    """Print the version and exit when ``--version`` is set."""
    if value:
        typer.echo(f"probelauf {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    project: Annotated[
        Path | None,
        typer.Option(help="Project directory or probelauf.toml. Default: search upwards."),
    ] = None,
    debug: Annotated[bool, typer.Option(help="Show tracebacks for errors.")] = False,
    version: Annotated[
        bool | None,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version."),
    ] = None,
) -> None:
    """Trial runs for your agents before they meet real users."""
    ctx.obj = {"project": project, "debug": debug}


def _handle_errors(exit_code: int = 1) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Turn expected errors into one ``error: ...`` line and an exit code."""

    def decorator(command: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(command)
        def wrapper(ctx: typer.Context, *args: Any, **kwargs: Any) -> Any:
            try:
                return command(ctx, *args, **kwargs)
            except EXPECTED_ERRORS as e:
                if ctx.obj["debug"]:
                    raise
                typer.echo(f"error: {e}", err=True)
                raise typer.Exit(exit_code) from None

        return wrapper

    return decorator


def _project(ctx: typer.Context) -> Project:
    """Load the project and its ``.env`` files."""
    project = load_project(ctx.obj["project"] or Path.cwd())
    load_dotenv(project.root.parent / ".env")
    load_dotenv(find_dotenv(usecwd=True))
    return project


def _resolve_run(project: Project, ref: str) -> Run:
    """Load a run by id, or the latest complete run for ``config@benchmark``."""
    if "@" in ref:
        config, _, benchmark = ref.partition("@")
        info = latest_run(project, config, benchmark)
        if info is None:
            raise StoreError(f"no complete run of config {config!r} on benchmark {benchmark!r}")
        return load_run(project, info.run_id)
    return load_run(project, ref)


def _rate(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


# --- commands --------------------------------------------------------------------------


@app.command()
@_handle_errors()
def validate(
    ctx: typer.Context,
    env: Annotated[
        bool,
        typer.Option(
            "--env",
            help="Also start the environment and re-run the tool calls in each scenario's "
            "history against its fixtures.",
        ),
    ] = False,
) -> None:
    """Check scenarios, agent configs, adapter factories and benchmarks."""
    project = _project(ctx)
    errors: list[str] = []
    warnings: list[str] = []

    ids: dict[str, Path] = {}
    loaded: list[tuple[Path, Scenario]] = []
    files = sorted([*project.scenarios_dir.glob("*.yaml"), *project.scenarios_dir.glob("*.yml")])
    for path in files:
        try:
            scenario = load_scenario(path)
        except ScenarioError as e:
            errors.append(str(e))
            continue
        if scenario.id in ids:
            errors.append(
                f"{path}: duplicate scenario id {scenario.id!r} (also in {ids[scenario.id]})"
            )
        ids[scenario.id] = path
        loaded.append((path, scenario))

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
    for draft in list_drafts(project):
        if not draft.valid:
            warnings.append(f"draft {draft.path} doesn't load; fix or reject it")

    benchmarks = list_benchmarks(project)
    for name in benchmarks:
        try:
            load_benchmark(project, name)
        except StoreError as e:
            warnings.append(f"{e} (it can no longer be run)")

    if env:
        errors += _check_histories(project, loaded)

    for line in errors:
        typer.echo(f"error    {line}", err=True)
    for line in warnings:
        typer.echo(f"warning  {line}", err=True)
    typer.echo(
        f"{len(ids)} scenario(s), {len(configs)} config(s), {len(benchmarks)} benchmark(s): "
        + (f"{len(errors)} error(s)" if errors else "ok")
    )
    if errors:
        raise typer.Exit(1)


def _check_histories(project: Project, scenarios: list[tuple[Path, Scenario]]) -> list[str]:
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
    try:
        environment.setup()
    except Exception as e:
        raise RunError(f"environment setup failed: {type(e).__name__}: {e}") from e
    errors: list[str] = []
    try:
        for path, scenario in with_calls:
            try:
                problems = check_history_calls(environment, scenario)
            except Exception as e:
                problems = [f"history can't be checked: {type(e).__name__}: {e}"]
            errors += [f"{path}: {line}" for line in problems]
    finally:
        environment.teardown()
    return errors


@app.command("release")
@_handle_errors()
def release_command(
    ctx: typer.Context, name: Annotated[str, typer.Argument(help="Benchmark name, e.g. v1.")]
) -> None:
    """Freeze the current scenarios as a new, immutable benchmark."""
    project = _project(ctx)
    env_version = project.make_environment().version()
    manifest = release(project, name, env_version)
    typer.echo(
        f"released {name}: {len(manifest.scenarios)} scenario(s), "
        f"environment {env_version} → {PROJECT_DIR}/benchmarks/{name}.json"
    )


@app.command("run")
@_handle_errors()
def run_command(
    ctx: typer.Context,
    config: Annotated[str, typer.Option("--config", "-c", help="Agent config name.")],
    benchmark: Annotated[
        str | None,
        typer.Option("--benchmark", "-b", help="Released benchmark. Default: draft run."),
    ] = None,
    k: Annotated[int | None, typer.Option("-k", min=1, help="Repeats per scenario.")] = None,
    only: Annotated[str | None, typer.Option(help="Glob on scenario ids.")] = None,
) -> None:
    """Run the scenarios with one agent config and record the results."""
    project = _project(ctx)
    run_id = run(project, config, benchmark=benchmark, k=k, scenario_filter=only, out=typer.echo)
    loaded = load_run(project, run_id)
    m = metrics(loaded.results)
    typer.echo(
        f"\n{run_id}: success rate {_rate(m.success_rate)}, pass^k {_rate(m.pass_k)}, "
        f"{m.errors} error(s)"
    )


def _draft_model() -> DraftModel:
    """The drafter model from ``PROBELAUF_DRAFTER_*``. Tests replace this function."""
    return JsonCompleter.from_env("PROBELAUF_DRAFTER", "drafting")


@app.command("draft")
@_handle_errors()
def draft_command(
    ctx: typer.Context,
    only: Annotated[str | None, typer.Option(help="Glob on trace ids, e.g. 'c-00*'.")] = None,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Draft at most this many traces.")
    ] = None,
) -> None:
    """Draft scenarios from traces and write them to drafts/ for review.

    Traces that already led to a scenario, a draft or a rejection are skipped, so the
    command can be run repeatedly.
    """
    project = _project(ctx)
    summary = draft_traces(project, _draft_model(), only=only, limit=limit, out=typer.echo)
    typer.echo("")
    for line in summary.lines():
        typer.echo(line)
    if summary.drafted:
        typer.echo("\nreview with: probelauf drafts, then approve or reject each draft")


@app.command("drafts")
@_handle_errors()
def drafts_command(ctx: typer.Context) -> None:
    """List the drafts waiting for review."""
    project = _project(ctx)
    drafts = list_drafts(project)
    if not drafts:
        typer.echo("no drafts")
        return
    width = max(len(d.id) for d in drafts)
    for d in drafts:
        state = "" if d.valid else "  (invalid YAML)"
        sources = ", ".join(d.source_traces) or "–"
        typer.echo(
            f"{d.id:<{width}}  {d.archetype:<14} validation {d.validation:<7} from {sources}{state}"
        )
    example = project.draft.drafts_dir / f"{drafts[0].id}.review.md"
    typer.echo(
        "\nthe evidence for each draft is in its review file, e.g.\n"
        f"{example.relative_to(project.root.parent)}"
    )


@app.command("approve")
@_handle_errors()
def approve_command(
    ctx: typer.Context, draft_id: Annotated[str, typer.Argument(help="Draft id.")]
) -> None:
    """Validate a draft and move it to scenarios/."""
    project = _project(ctx)
    path = approve(project, draft_id)
    typer.echo(f"approved {draft_id} → {path.relative_to(project.root.parent)}")


@app.command("reject")
@_handle_errors()
def reject_command(
    ctx: typer.Context,
    draft_id: Annotated[str, typer.Argument(help="Draft id.")],
    reason: Annotated[str, typer.Option(help="Why; the drafter learns from it.")],
    redraft: Annotated[
        bool, typer.Option(help="Draft its trace again on the next `probelauf draft`.")
    ] = False,
) -> None:
    """Delete a draft and record the reason in drafts/rejected.jsonl."""
    project = _project(ctx)
    reject(project, draft_id, reason, redraft=redraft)
    suffix = "; its trace will be drafted again on the next `probelauf draft`" if redraft else ""
    typer.echo(f"rejected {draft_id}{suffix}")


@app.command("runs")
@_handle_errors()
def runs_command(
    ctx: typer.Context,
    config: Annotated[str | None, typer.Option("--config", "-c")] = None,
    benchmark: Annotated[str | None, typer.Option("--benchmark", "-b")] = None,
) -> None:
    """List runs, oldest first."""
    project = _project(ctx)
    infos = [
        i
        for i in list_runs(project)
        if (config is None or i.config.name == config)
        and (benchmark is None or i.benchmark == benchmark)
    ]
    if not infos:
        typer.echo("no runs")
        return
    width = max(len(i.run_id) for i in infos)
    typer.echo(f"{'run':<{width}}  {'config':<12} {'benchmark':<10} {'env':<12} {'k':>2} success")
    for info in infos:
        m = metrics(load_run(project, info.run_id).results)
        state = "" if info.complete else ("  interrupted" if info.interrupted else "  unfinished")
        typer.echo(
            f"{info.run_id:<{width}}  {info.config.name:<12} {info.benchmark:<10} "
            f"{info.environment_version[:12]:<12} {info.k:>2} {_rate(m.success_rate):>7}{state}"
        )


RunRef = Annotated[str, typer.Argument(help="Run id, or config@benchmark for its latest run.")]


@app.command("compare")
@_handle_errors()
def compare_command(ctx: typer.Context, baseline: RunRef, candidate: RunRef) -> None:
    """Compare two runs of the same benchmark, scenario by scenario."""
    project = _project(ctx)
    comparison = compare(_resolve_run(project, baseline), _resolve_run(project, candidate))
    typer.echo(format_report(comparison, gate(comparison)))


@app.command("gate")
@_handle_errors(exit_code=3)
def gate_command(ctx: typer.Context, baseline: RunRef, candidate: RunRef) -> None:
    """Compare two runs and exit with the decision: 0 pass, 1 review, 2 block, 3 invalid."""
    project = _project(ctx)
    comparison = compare(_resolve_run(project, baseline), _resolve_run(project, candidate))
    decision = gate(comparison)
    typer.echo(format_report(comparison, decision))
    raise typer.Exit(decision.code)


@app.command("show")
@_handle_errors()
def show_command(
    ctx: typer.Context,
    run_ref: Annotated[str, typer.Argument(metavar="RUN", help="Run id or config@benchmark.")],
    scenario: Annotated[str | None, typer.Argument(help="Show this scenario in detail.")] = None,
    repeat: Annotated[
        int | None, typer.Option("--repeat", "-r", min=1, help="Only this repeat.")
    ] = None,
    failed: Annotated[
        bool, typer.Option("--failed", help="Only attempts that didn't pass.")
    ] = False,
) -> None:
    """Show a run's summary, or attempts in detail: checks, tool calls, reply, state diff.

    With a SCENARIO, --repeat or --failed, matching attempts are shown in detail, e.g.
    ``show RUN --failed`` for every failed attempt of the run.
    """
    project = _project(ctx)
    loaded = _resolve_run(project, run_ref)
    info = loaded.info
    if scenario is None and repeat is None and not failed:
        _show_summary(loaded)
        return
    if scenario is not None and not any(r.scenario_id == scenario for r in loaded.results):
        raise StoreError(f"scenario {scenario!r} isn't in run {info.run_id}")
    results = [
        r
        for r in loaded.results
        if (scenario is None or r.scenario_id == scenario)
        and (repeat is None or r.repeat == repeat)
        and (not failed or r.status != "pass")
    ]
    if not results:
        typer.echo("no matching attempts")
        return
    for result in results:
        _show_attempt(project, info.run_id, result)


def _show_attempt(project: Project, run_id: str, result: Result) -> None:
    """Print one attempt: its checks, then its transcript."""
    sid = result.scenario_id
    typer.echo(f"=== {sid} #{result.repeat}  {result.status}  {result.duration_s:.1f}s")
    if result.error:
        typer.echo(f"error: {result.error}")
    for check in result.checks:
        mark = "pass" if check.passed else "FAIL"
        typer.echo(f"  {mark}  {check.name}" + (f": {check.detail}" if check.detail else ""))
    try:
        transcript = load_transcript(project, run_id, sid, result.repeat)
    except StoreError:
        typer.echo("  (no transcript)\n")
        return
    typer.echo("")
    for message in transcript.history:
        for call in message.tool_calls:
            outcome = f"error: {call.error}" if call.error else _short(call.result)
            typer.echo(f"  tool:  {call.name}({_short(call.args)}) → {outcome}   (history)")
        label = "user: " if message.role == "user" else "agent:"
        typer.echo(f"  {label} {message.content}   (history)")
    typer.echo(f"  user:  {transcript.opening_message}")
    for call in transcript.tool_calls:
        outcome = f"error: {call.error}" if call.error else _short(call.result)
        typer.echo(f"  tool:  {call.name}({_short(call.args)}) → {outcome}")
    typer.echo(f"  reply: {transcript.reply}")
    if transcript.extracted_facts is not None:
        typer.echo(f"  facts: {_short(transcript.extracted_facts)}")
    if transcript.snapshot_before is not None and transcript.snapshot_after is not None:
        diff = diff_snapshots(transcript.snapshot_before, transcript.snapshot_after)
        typer.echo("  state: " + ("unchanged" if not diff else "\n         ".join(diff)))
    typer.echo("")


def _show_summary(loaded: Run) -> None:
    info, m = loaded.info, metrics(loaded.results)
    state = "complete" if info.complete else ("interrupted" if info.interrupted else "unfinished")
    typer.echo(
        f"run        {info.run_id} ({state})\n"
        f"config     {info.config.name}@{info.config.sha256[:7]}\n"
        f"benchmark  {info.benchmark}\n"
        f"env        {info.environment_version}\n"
        f"extractor  {info.extractor_model or '–'}\n"
        f"k          {info.k}\n"
        f"success    {_rate(m.success_rate)}  pass^k {_rate(m.pass_k)}  errors {m.errors}\n"
    )
    by_scenario: dict[str, list[Any]] = {}
    for r in loaded.results:
        by_scenario.setdefault(r.scenario_id, []).append(r)
    width = max((len(s) for s in by_scenario), default=0)
    for sid, results in by_scenario.items():
        statuses = " ".join(r.status for r in results)
        failed = sorted({c.name for r in results for c in r.checks if not c.passed})
        suffix = f"  failed: {', '.join(failed)}" if failed else ""
        typer.echo(f"{sid:<{width}}  {statuses}{suffix}")


def _short(value: Any, limit: int = 160) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"
