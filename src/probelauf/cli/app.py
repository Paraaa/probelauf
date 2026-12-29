"""The commands of ``probelauf``.

Every command runs in the project found by searching upwards from the current directory for
``.probelauf/probelauf.toml``; ``--project PATH`` overrides that. Model endpoints are read
from the environment and the nearest ``.env`` above the project, see
:mod:`probelauf.project.settings`.

Each command builds one output model and prints it: rendered for the terminal by
:mod:`~probelauf.cli.render`, or as JSON with ``--format json``. Results go to stdout;
progress, hints and errors to stderr. A :exc:`~probelauf.exceptions.ProbelaufError` prints
one line and exits with ``1``; ``--debug`` shows the traceback instead.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, cast

import typer
from pydantic import BaseModel
from rich.console import RenderableType
from rich.text import Text
from typer.core import TyperGroup

from probelauf import __version__
from probelauf.cli import render
from probelauf.cli.console import Consoles, make_consoles
from probelauf.cli.models import ApproveReport, InitReport, RejectReport
from probelauf.cli.progress import draft_progress, optimize_progress, run_progress
from probelauf.comparing.compare import compare
from probelauf.comparing.reports import (
    attempts_report,
    compare_report,
    run_list,
    run_report,
    run_table,
)
from probelauf.drafting.draft import DraftModel
from probelauf.drafting.pipeline import draft_traces
from probelauf.drafting.review import DraftList, approve, list_drafts, reject
from probelauf.exceptions import ProbelaufError
from probelauf.llm import completer_from_settings
from probelauf.optimizing.optimize import optimize
from probelauf.optimizing.optimizer import Optimizer, load_optimizer
from probelauf.project.config import Project, load_project
from probelauf.project.constants import PROJECT_DIR
from probelauf.project.exceptions import StoreError
from probelauf.project.init import init_example, init_project, init_skills
from probelauf.project.store import (
    Result,
    Transcript,
    list_runs,
    load_run,
    load_transcript,
    release,
    resolve_run,
)
from probelauf.project.validate import validate_project
from probelauf.running.run import run


@dataclass(frozen=True)
class State:
    """What every command gets from the global options, as ``ctx.obj``.

    Attributes:
        project (Path | None): ``--project``, or ``None`` to search from the current folder.
        debug (bool): ``--debug``: raise errors with their traceback.
        consoles (Consoles): Where to print.
    """

    project: Path | None
    debug: bool
    consoles: Consoles

    def load_project(self) -> Project:
        """Load the project from ``--project`` or the current folder.

        Returns:
            Project: The project.
        """
        return load_project(self.project or Path.cwd())


class _Commands(TyperGroup):
    """The command group: turns a :exc:`ProbelaufError` into one line and exit code ``1``."""

    # ``ctx`` is typer's vendored click context, a private type; ``Any`` keeps the override
    # compatible without importing it.
    def invoke(self, ctx: Any) -> Any:
        try:
            return super().invoke(ctx)
        except ProbelaufError as e:
            state = ctx.obj
            if not isinstance(state, State) or state.debug:
                raise
            state.consoles.err.print(Text.assemble(("error: ", "bad"), str(e)), soft_wrap=True)
            raise typer.Exit(1) from None


app = typer.Typer(
    cls=_Commands,
    help="Test your agent before your users do.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)


class OutputFormat(StrEnum):
    """How a command prints its result."""

    text = "text"
    json = "json"


FormatOption = Annotated[
    OutputFormat,
    typer.Option("--format", "-f", help="text for the terminal, or json for other tools."),
]


class SplitChoice(StrEnum):
    """A scenario set, see :mod:`probelauf.core.split`."""

    train = "train"
    test = "test"


RunRef = Annotated[str, typer.Argument(help="Run id, or config@benchmark for its latest run.")]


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
    """Test your agent before your users do."""
    ctx.obj = State(project=project, debug=debug, consoles=make_consoles())


def _state(ctx: typer.Context) -> State:
    """The global options of the current command."""
    return cast(State, ctx.obj)


def _print(state: State, fmt: OutputFormat, model: BaseModel, view: RenderableType) -> None:
    """Print a command's result: its model as JSON, or its rendered view."""
    if fmt is OutputFormat.json:
        state.consoles.json(model)
    else:
        state.consoles.result(view)


# --- commands --------------------------------------------------------------------------


@app.command("init")
def init_command(
    ctx: typer.Context,
    path: Annotated[
        Path, typer.Argument(help="Root of the system under test. Default: current directory.")
    ] = Path(),
    example: Annotated[
        str | None,
        typer.Option(
            "--example",
            help="Copy a bundled example system to learn on, e.g. invoicing (see the tutorial).",
        ),
    ] = None,
    skills: Annotated[
        bool,
        typer.Option(
            "--skills",
            help="Also copy the Claude Code skills into .claude/skills/. In an existing "
            "project, only copy (or update) them.",
        ),
    ] = False,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Create .probelauf/ with probelauf.toml, a baseline config and the adapters to fill in."""
    state = _state(ctx)
    if skills and example is None and (path / PROJECT_DIR).is_dir():
        report = InitReport(
            root=path.resolve(),
            files=[],
            skills=init_skills(path),
            next_steps=["ask Claude Code to review your drafts or to integrate your system"],
        )
        _print(state, fmt, report, render.init_view(report))
        return
    if example is not None:
        written = init_example(example, path)
        report = InitReport(
            root=path.resolve(),
            example=example,
            files=written,
            next_steps=["follow the tutorial, starting with .probelauf/probelauf.toml"],
        )
    else:
        project = init_project(path)
        report = InitReport(
            root=project.root,
            files=sorted(p for p in project.root.rglob("*") if p.is_file()),
            next_steps=[
                "ask Claude Code to integrate this system with Probelauf (init --skills), "
                f"or fill in the TODOs in {project.root / 'probelauf_adapters.py'}",
                "write scenarios into .probelauf/scenarios/, or put traces into "
                ".probelauf/traces/ and run probelauf draft",
                "probelauf validate, then probelauf run -c baseline",
            ],
        )
    if skills:
        report = report.model_copy(update={"skills": init_skills(path)})
    _print(state, fmt, report, render.init_view(report))


@app.command()
def validate(
    ctx: typer.Context,
    env: Annotated[
        bool,
        typer.Option(
            "--env",
            help="Also start the environment, call its describe() and re-run the tool calls in "
            "each scenario's history against its fixtures.",
        ),
    ] = False,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Check scenarios, agent configs, adapter factories and benchmarks."""
    state = _state(ctx)
    report = validate_project(state.load_project(), env=env)
    _print(state, fmt, report, render.validation_view(report))
    if not report.ok:
        raise typer.Exit(1)


@app.command("release")
def release_command(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Benchmark name, e.g. v1.")],
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Freeze the current scenarios as a new, immutable benchmark."""
    state = _state(ctx)
    project = state.load_project()
    manifest = release(project, name, project.make_environment().version())
    _print(
        state, fmt, manifest, render.release_view(manifest, f"{PROJECT_DIR}/benchmarks/{name}.json")
    )


@app.command("run")
def run_command(
    ctx: typer.Context,
    config: Annotated[str, typer.Option("--config", "-c", help="Agent config name.")],
    benchmark: Annotated[
        str | None,
        typer.Option("--benchmark", "-b", help="Released benchmark. Default: draft run."),
    ] = None,
    k: Annotated[int | None, typer.Option("-k", min=1, help="Repeats per scenario.")] = None,
    only: Annotated[str | None, typer.Option(help="Glob on scenario ids.")] = None,
    split: Annotated[
        SplitChoice | None,
        typer.Option(help="Run only the training or the test set, see [optimize] test_share."),
    ] = None,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Run the scenarios with one agent config and record the results."""
    state = _state(ctx)
    project = state.load_project()
    with run_progress(state.consoles.err) as on_event:
        run_id = run(
            project,
            config,
            benchmark=benchmark,
            k=k,
            scenario_filter=only,
            split=split.value if split else None,
            on_event=on_event,
        )
    report = run_report(load_run(project, run_id))
    _print(state, fmt, report, render.run_view(report, scenarios=False))
    if fmt is OutputFormat.text:
        state.consoles.err.print(Text(f"details: probelauf show {run_id} --failed", style="muted"))


def _draft_model(project: Project) -> DraftModel:
    """The drafter model from ``[models.drafter]``. Tests replace this function."""
    return completer_from_settings(project.models.drafter, project.env_file)


@app.command("draft")
def draft_command(
    ctx: typer.Context,
    only: Annotated[str | None, typer.Option(help="Glob on trace ids, e.g. 'c-00*'.")] = None,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Draft at most this many traces.")
    ] = None,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Draft scenarios from traces and write them to drafts/ for review.

    Traces that already led to a scenario, a draft or a rejection are skipped, so the
    command can be run repeatedly.
    """
    state = _state(ctx)
    project = state.load_project()
    model = _draft_model(project)
    with draft_progress(state.consoles.err) as on_event:
        summary = draft_traces(project, model, only=only, limit=limit, on_event=on_event)
    _print(state, fmt, summary, render.draft_summary_view(summary))


def _optimizer(project: Project) -> Optimizer:
    """The project's optimizer, see :func:`load_optimizer`. Tests replace this function."""
    return load_optimizer(project)


@app.command("optimize")
def optimize_command(
    ctx: typer.Context,
    config: Annotated[str, typer.Option("--config", "-c", help="Agent config to start from.")],
    benchmark: Annotated[str, typer.Option("--benchmark", "-b", help="Released benchmark.")],
    rounds: Annotated[
        int | None, typer.Option(min=1, help="Candidates to try. Default: [optimize] rounds.")
    ] = None,
    k: Annotated[int | None, typer.Option("-k", min=1, help="Repeats per scenario.")] = None,
    out: Annotated[
        str | None,
        typer.Option(help="Name of the proposed config. Default: <config>-optimized."),
    ] = None,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Improve the system prompt and tool descriptions on the training set.

    Each round, the optimizer proposes prompts; a candidate is kept if it passes more of the
    training set and breaks no scenario. The best one is then judged on the test set and
    written to configs/ for you to review. Nothing else changes.
    """
    state = _state(ctx)
    project = state.load_project()
    optimizer = _optimizer(project)
    with optimize_progress(state.consoles.err) as on_event:
        report = optimize(
            project, config, benchmark, optimizer, rounds=rounds, k=k, out=out, on_event=on_event
        )
    _print(state, fmt, report, render.optimization_view(report))


@app.command("drafts")
def drafts_command(ctx: typer.Context, fmt: FormatOption = OutputFormat.text) -> None:
    """List the drafts waiting for review."""
    state = _state(ctx)
    project = state.load_project()
    report = DraftList(drafts=list_drafts(project))
    _print(state, fmt, report, render.draft_list_view(report, str(project.root.parent)))


@app.command("approve")
def approve_command(
    ctx: typer.Context,
    draft_id: Annotated[str, typer.Argument(help="Draft id.")],
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Validate a draft and move it to scenarios/."""
    state = _state(ctx)
    project = state.load_project()
    path = approve(project, draft_id)
    report = ApproveReport(draft_id=draft_id, scenario=path.relative_to(project.root.parent))
    _print(state, fmt, report, render.approve_view(report))


@app.command("reject")
def reject_command(
    ctx: typer.Context,
    draft_id: Annotated[str, typer.Argument(help="Draft id.")],
    reason: Annotated[str, typer.Option(help="Why; the drafter learns from it.")],
    redraft: Annotated[
        bool, typer.Option(help="Draft its trace again on the next `probelauf draft`.")
    ] = False,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Delete a draft and record the reason in drafts/rejected.jsonl."""
    state = _state(ctx)
    reject(state.load_project(), draft_id, reason, redraft=redraft)
    report = RejectReport(draft_id=draft_id, reason=reason, redraft=redraft)
    _print(state, fmt, report, render.reject_view(report))


@app.command("runs")
def runs_command(
    ctx: typer.Context,
    config: Annotated[str | None, typer.Option("--config", "-c")] = None,
    benchmark: Annotated[str | None, typer.Option("--benchmark", "-b")] = None,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """List runs, oldest first."""
    state = _state(ctx)
    project = state.load_project()
    infos = [
        i
        for i in list_runs(project)
        if (config is None or i.config.name == config)
        and (benchmark is None or i.benchmark == benchmark)
    ]
    report = run_list([load_run(project, i.run_id) for i in infos])
    _print(state, fmt, report, render.run_list_view(report))


@app.command("compare")
def compare_command(
    ctx: typer.Context,
    baseline: RunRef,
    candidate: RunRef,
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Compare two runs of the same benchmark, scenario by scenario."""
    state = _state(ctx)
    project = state.load_project()
    report = compare_report(
        compare(resolve_run(project, baseline), resolve_run(project, candidate))
    )
    _print(state, fmt, report, render.compare_view(report))


@app.command("table")
def table_command(
    ctx: typer.Context,
    runs: Annotated[
        list[str],
        typer.Argument(help="Run ids, or config@benchmark for a config's latest run."),
    ],
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Show runs side by side: one column per config, one row per scenario.

    Runs of the same config share a column, e.g. its run on the training set and its run
    on the test set. All runs must be on the same benchmark.
    """
    state = _state(ctx)
    project = state.load_project()
    report = run_table([resolve_run(project, ref) for ref in runs])
    _print(state, fmt, report, render.table_view(report))


@app.command("show")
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
    fmt: FormatOption = OutputFormat.text,
) -> None:
    """Show a run's summary, or attempts in detail: checks, tool calls, reply, state diff.

    With a SCENARIO, --repeat or --failed, matching attempts are shown in detail, e.g.
    ``show RUN --failed`` for every failed attempt of the run.
    """
    state = _state(ctx)
    project = state.load_project()
    loaded = resolve_run(project, run_ref)
    run_id = loaded.info.run_id
    if scenario is None and repeat is None and not failed:
        summary = run_report(loaded)
        _print(state, fmt, summary, render.run_view(summary))
        return
    if scenario is not None and not any(r.scenario_id == scenario for r in loaded.results):
        raise StoreError(f"scenario {scenario!r} isn't in run {run_id}")
    results = [
        r
        for r in loaded.results
        if (scenario is None or r.scenario_id == scenario)
        and (repeat is None or r.repeat == repeat)
        and (not failed or r.status != "pass")
    ]
    report = attempts_report(run_id, [(r, _transcript(project, run_id, r)) for r in results])
    _print(state, fmt, report, render.attempts_view(report))


def _transcript(project: Project, run_id: str, result: Result) -> Transcript | None:
    """The attempt's transcript, ``None`` if it has none."""
    try:
        return load_transcript(project, run_id, result.scenario_id, result.repeat)
    except StoreError:
        return None
