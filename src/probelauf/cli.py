"""Command line interface.

Every command runs in the project found by searching upwards from the current directory for
``.probelauf/probelauf.toml``; ``--project PATH`` overrides that. ``.env`` is loaded from the
project root (the folder that contains ``.probelauf/``), then from the current directory.

Errors print one line and exit with ``1``, or with ``3`` (invalid) for ``gate``, so CI never
mistakes a broken setup for a review. ``--debug`` shows the traceback instead.
"""

import functools
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from dotenv import find_dotenv, load_dotenv

from probelauf import __version__
from probelauf.comparing.compare import Comparison, Decision, compare, gate
from probelauf.comparing.formats import (
    format_attempts_json,
    format_report_json,
    format_report_markdown,
    format_run_json,
)
from probelauf.comparing.report import (
    format_attempt,
    format_report,
    format_run,
    format_run_line,
    format_run_list,
)
from probelauf.core.scenario import ScenarioError
from probelauf.drafting.draft import DraftModel
from probelauf.drafting.pipeline import draft_traces
from probelauf.drafting.review import ReviewError, approve, list_drafts, reject
from probelauf.drafting.trace import TraceError
from probelauf.llm import JsonCompleter, LlmError
from probelauf.project.config import (
    ConfigError,
    Project,
    load_project,
)
from probelauf.project.constants import PROJECT_DIR
from probelauf.project.init import init_project
from probelauf.project.store import (
    Result,
    StoreError,
    Transcript,
    list_runs,
    load_run,
    load_transcript,
    release,
    resolve_run,
)
from probelauf.project.validate import validate_project
from probelauf.running.extract import ExtractionError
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


# --- commands --------------------------------------------------------------------------


@app.command("init")
@_handle_errors()
def init_command(
    ctx: typer.Context,
    path: Annotated[
        Path, typer.Argument(help="Root of the system under test. Default: current directory.")
    ] = Path(),
) -> None:
    """Create .probelauf/ with a config, an example scenario and adapter templates."""
    project = init_project(path)
    typer.echo(f"created {project.root}")
    for line in (
        "next:",
        f"  1. fill in the TODOs in {project.root / 'probelauf_adapters.py'}",
        "  2. probelauf validate",
        "  3. probelauf run -c baseline",
    ):
        typer.echo(line)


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
    report = validate_project(_project(ctx), env=env)
    for line in report.errors:
        typer.echo(f"error    {line}", err=True)
    for line in report.warnings:
        typer.echo(f"warning  {line}", err=True)
    typer.echo(
        f"{report.scenarios} scenario(s), {report.configs} config(s), "
        f"{report.benchmarks} benchmark(s): "
        + (f"{len(report.errors)} error(s)" if report.errors else "ok")
    )
    if not report.ok:
        raise typer.Exit(1)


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
    typer.echo("\n" + format_run_line(load_run(project, run_id)))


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
    typer.echo(format_run_list([load_run(project, i.run_id) for i in infos]))


RunRef = Annotated[str, typer.Argument(help="Run id, or config@benchmark for its latest run.")]


class ReportFormat(StrEnum):
    """Output format of ``compare`` and ``gate``."""

    text = "text"
    md = "md"
    json = "json"


class ShowFormat(StrEnum):
    """Output format of ``show``."""

    text = "text"
    json = "json"


FormatOption = Annotated[
    ReportFormat,
    typer.Option("--format", "-f", help="text for the terminal, md for a PR comment, or json."),
]


def _render(comparison: Comparison, decision: Decision, fmt: ReportFormat) -> str:
    """The comparison in the requested format."""
    if fmt is ReportFormat.md:
        return format_report_markdown(comparison, decision)
    if fmt is ReportFormat.json:
        return format_report_json(comparison, decision)
    return format_report(comparison, decision)


@app.command("compare")
@_handle_errors()
def compare_command(
    ctx: typer.Context,
    baseline: RunRef,
    candidate: RunRef,
    fmt: FormatOption = ReportFormat.text,
) -> None:
    """Compare two runs of the same benchmark, scenario by scenario."""
    project = _project(ctx)
    comparison = compare(resolve_run(project, baseline), resolve_run(project, candidate))
    typer.echo(_render(comparison, gate(comparison), fmt))


@app.command("gate")
@_handle_errors(exit_code=3)
def gate_command(
    ctx: typer.Context,
    baseline: RunRef,
    candidate: RunRef,
    fmt: FormatOption = ReportFormat.text,
) -> None:
    """Compare two runs and exit with the decision: 0 pass, 1 review, 2 block, 3 invalid."""
    project = _project(ctx)
    comparison = compare(resolve_run(project, baseline), resolve_run(project, candidate))
    decision = gate(comparison)
    typer.echo(_render(comparison, decision, fmt))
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
    fmt: Annotated[
        ShowFormat, typer.Option("--format", "-f", help="text, or json for other tools.")
    ] = ShowFormat.text,
) -> None:
    """Show a run's summary, or attempts in detail: checks, tool calls, reply, state diff.

    With a SCENARIO, --repeat or --failed, matching attempts are shown in detail, e.g.
    ``show RUN --failed`` for every failed attempt of the run.
    """
    project = _project(ctx)
    loaded = resolve_run(project, run_ref)
    info = loaded.info
    if scenario is None and repeat is None and not failed:
        typer.echo(format_run_json(loaded) if fmt is ShowFormat.json else format_run(loaded))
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
    attempts = [(r, _transcript(project, info.run_id, r)) for r in results]
    if fmt is ShowFormat.json:
        typer.echo(format_attempts_json(attempts))
        return
    if not attempts:
        typer.echo("no matching attempts")
        return
    for result, transcript in attempts:
        typer.echo(format_attempt(result, transcript))


def _transcript(project: Project, run_id: str, result: Result) -> Transcript | None:
    """The attempt's transcript, ``None`` if it has none."""
    try:
        return load_transcript(project, run_id, result.scenario_id, result.repeat)
    except StoreError:
        return None
