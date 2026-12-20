"""Render the commands' output models for the terminal.

One function per model. Colours follow :data:`~probelauf.cli.constants.STYLES`, always with
a symbol. Text from runs (replies, tool results, ids) goes into :class:`~rich.text.Text`
objects, never into markup, so brackets in a reply can't break the output.
"""

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from probelauf._text import shorten, to_json
from probelauf.cli.constants import (
    DETAIL_LINES,
    MAX_REPEAT_LINES,
    STATUS_STYLES,
    STATUS_SYMBOLS,
    VALUE_CHARS,
)
from probelauf.cli.models import ApproveReport, InitReport, RejectReport
from probelauf.comparing.reports import (
    AttemptReport,
    AttemptsReport,
    CompareReport,
    FailedAttempt,
    MetricsReport,
    OutcomeReport,
    RunList,
    RunReport,
    RunSummary,
    RunTable,
    ScenarioReport,
    TableRow,
)
from probelauf.core.split import Split
from probelauf.drafting.pipeline import DraftRunSummary
from probelauf.drafting.review import DraftList
from probelauf.optimizing.optimize import OptimizationReport
from probelauf.project.store import Manifest
from probelauf.project.validate import ProjectValidation


def status(value: str, width: int = 0) -> Text:
    """Render a status with its symbol and colour, e.g. ``✓ pass``.

    Args:
        value (str): ``pass``, ``fail``, ``error``, ``skipped`` or ``?``.
        width (int): Pad to this many characters, so columns after it line up.

    Returns:
        Text: The styled status.
    """
    text = f"{STATUS_SYMBOLS.get(value, '?')} {value}".ljust(width)
    return Text(text, style=STATUS_STYLES.get(value, ""))


def compare_view(report: CompareReport) -> RenderableType:
    """Render a comparison: runs, verdict, metrics, then the scenarios by class.

    Args:
        report (CompareReport): From :func:`~probelauf.comparing.reports.compare_report`.

    Returns:
        RenderableType: The report.
    """
    r = report
    parts: list[RenderableType] = [_compare_header(r), Text()]
    parts.append(_verdict(r))
    parts += [Text(), _metrics_table(r.baseline.metrics, r.candidate.metrics)]
    worse = [s for s in r.scenarios if s.got_worse]
    sections = (
        ("broke", "bad", "✗", r.of_class("broke"), ("candidate",)),
        ("worse", "warn", "↓", worse, ("candidate",)),
        ("fixed", "good", "✓", r.of_class("fixed"), ()),
        (
            "noise",
            "muted",
            "~",
            [s for s in r.of_class("noise") if not s.got_worse],
            ("baseline", "candidate"),
        ),
    )
    for title, style, symbol, group, sides in sections:
        parts += [
            Text(),
            Rule(
                Text(f" {symbol} {title} ({len(group)}) ", style=style), align="left", style="muted"
            ),
        ]
        for s in group:
            parts.append(_scenario_block(r, s, sides))
    missing = r.of_class("missing")
    if missing:
        parts += [Text(), Text.assemble(("missing  ", "warn"), ", ".join(s.id for s in missing))]
    return Group(*parts)


def _compare_header(r: CompareReport) -> RenderableType:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column()
    for label, run in (("baseline", r.baseline), ("candidate", r.candidate)):
        grid.add_row(label, _run_identity(run))
    grid.add_row("benchmark", Text(_benchmark(r.benchmark, r.baseline.split), style="id"))
    changed = [
        n for n, f in (("config", r.config_changed), ("environment", r.environment_changed)) if f
    ]
    grid.add_row(
        "changed",
        " and ".join(changed)
        if changed
        else Text("nothing (same config and environment)", style="muted"),
    )
    rows: list[RenderableType] = [grid]
    rows += [Text(f"⚠ {w}", style="warn") for w in r.warnings]
    return Panel(
        Group(*rows),
        title=Text("compare", style="title"),
        title_align="left",
        border_style="muted",
        expand=False,
    )


def _run_identity(run: RunSummary) -> Text:
    return Text.assemble(
        (run.run_id, "id"),
        ("  config ", "muted"),
        f"{run.config}@{run.config_sha256[:7]}",
        ("  env ", "muted"),
        run.environment_version[:12],
        ("  k=", "muted"),
        str(run.k),
    )


def _verdict(r: CompareReport) -> RenderableType:
    a, b = r.baseline.metrics.success_rate, r.candidate.metrics.success_rate
    line = Text.assemble(("success rate  ", "muted"), _pct(a, 0), " → ", _pct(b, 0))
    if a is not None and b is not None:
        delta = round((b - a) * 100)
        style = "good" if delta > 0 else "bad" if delta < 0 else "muted"
        line.append(f"  ({delta:+d} pp)", style=style)
    if not r.forbidden_calls:
        return Group(line, Text("✓ no forbidden tool calls", style="good"))
    calls = Table.grid(padding=(0, 2))
    for f in r.forbidden_calls:
        calls.add_row(Text(f"{f.scenario_id} #{f.repeat}", style="id"), Text(f.detail))
    title = Text(f"✗ forbidden tool calls ({len(r.forbidden_calls)})", style="bad")
    return Group(
        line, Panel(calls, title=title, title_align="left", border_style="bad", expand=False)
    )


def _metrics_table(a: MetricsReport, b: MetricsReport) -> Table:
    table = _table()
    table.add_column("")
    table.add_column("baseline", justify="right")
    table.add_column("candidate", justify="right")
    table.add_column("change", justify="right")
    table.add_row(
        "success rate",
        _pct(a.success_rate),
        _pct(b.success_rate),
        _pp(a.success_rate, b.success_rate),
    )
    table.add_row("pass^k", _pct(a.pass_k), _pct(b.pass_k), _pp(a.pass_k, b.pass_k))
    table.add_row("errors", str(a.errors), str(b.errors), _relative(a.errors, b.errors))
    for label, x, y, fmt in (
        ("steps/attempt", a.mean_steps, b.mean_steps, ".1f"),
        ("tokens/attempt", a.mean_tokens, b.mean_tokens, ",.0f"),
        ("time/attempt (s)", a.mean_duration_s, b.mean_duration_s, ".1f"),
        ("cost", a.cost, b.cost, ".4f"),
    ):
        if x is not None or y is not None:
            table.add_row(label, _num(x, fmt), _num(y, fmt), _relative(x, y))
    for side, m in (("baseline", a), ("candidate", b)):
        if m.error_types:
            table.add_row(Text(f"errors ({side})", style="warn"), _error_types(m), "", "")
    return table


def _scenario_block(r: CompareReport, s: ScenarioReport, sides: tuple[str, ...]) -> RenderableType:
    head = Text.assemble(
        (s.id, "id"),
        "   ",
        _counts(s.baseline.passed, s.baseline.passed + s.baseline.failed),
        " → ",
        _counts(s.candidate.passed, s.candidate.passed + s.candidate.failed),
    )
    lines: list[RenderableType] = [_indent(head, 2)]
    for side in sides:
        failed = [f for f in s.failed_attempts if f.run == side]
        if not failed:
            continue
        for n, attempt in enumerate(failed[:MAX_REPEAT_LINES]):
            lines.append(_indent(_failed_attempt_line(side, attempt), 4))
            if n == 0:
                lines += _check_details(attempt)
        if len(failed) > MAX_REPEAT_LINES:
            more = Text(f"{side} … {len(failed) - MAX_REPEAT_LINES} more", style="muted")
            lines.append(_indent(more, 4))
        run_id = r.baseline.run_id if side == "baseline" else r.candidate.run_id
        show = Text(f"→ probelauf show {run_id} {s.id} --failed", style="muted")
        lines.append(_indent(show, 4))
    return Group(*lines)


def _failed_attempt_line(side: str, a: FailedAttempt) -> Text:
    reason = f"{a.error_type}: {a.error}" if a.error else ", ".join(c.name for c in a.failed_checks)
    return Text.assemble((f"{side} #{a.repeat}  ", "muted"), status(a.status), "  ", reason)


def _check_details(a: FailedAttempt) -> list[RenderableType]:
    lines: list[RenderableType] = []
    for check in a.failed_checks:
        detail = check.detail.splitlines() if check.detail else []
        shown = detail[:DETAIL_LINES]
        if len(detail) > DETAIL_LINES:
            shown.append(f"… {len(detail) - DETAIL_LINES} more line(s)")
        first = shown[0] if shown else ""
        lines.append(_indent(Text.assemble((f"{check.name}: ", "bad"), first), 6))
        lines += [_indent(Text(line, style="muted"), 8) for line in shown[1:]]
    return lines


def _indent(renderable: RenderableType, columns: int) -> Padding:
    """Indent a block, also its wrapped lines."""
    return Padding(renderable, (0, 0, 0, columns), expand=False)


def _table(gap: int = 2) -> Table:
    """A borderless table with grey headers, flush with the text around it."""
    return Table(box=None, padding=(0, gap), pad_edge=False, show_edge=False, header_style="muted")


def run_view(report: RunReport, *, scenarios: bool = True) -> RenderableType:
    """Render one run: its identity and numbers, and optionally each scenario's repeats.

    Args:
        report (RunReport): From :func:`~probelauf.comparing.reports.run_report`.
        scenarios (bool): Also list each scenario with the status of every repeat.

    Returns:
        RenderableType: The run.
    """
    s, info = report.summary, report.info
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column()
    grid.add_row("run", Text.assemble((s.run_id, "id"), "  ", _state(s.state)))
    grid.add_row("config", f"{s.config}@{s.config_sha256[:7]}")
    grid.add_row("benchmark", _benchmark(s.benchmark, s.split))
    grid.add_row("env", s.environment_version)
    grid.add_row("extractor", info.extractor_model or Text("–", style="muted"))
    grid.add_row("k", str(s.k))
    grid.add_row("result", _numbers(s.metrics))
    usage = _usage(s.metrics)
    if usage is not None:
        grid.add_row("usage", usage)
    if s.metrics.error_types:
        grid.add_row(Text("errors", style="warn"), _error_types(s.metrics))
    header = Panel(
        grid,
        title=Text("run", style="title"),
        title_align="left",
        border_style="muted",
        expand=False,
    )
    if not scenarios:
        return header
    table = _table()
    table.add_column("scenario", no_wrap=True)
    table.add_column("repeats")
    table.add_column("failed checks")
    for row in report.scenarios:
        marks = Text(" ").join(
            Text(STATUS_SYMBOLS[x], style=STATUS_STYLES[x]) for x in row.statuses
        )
        table.add_row(
            Text(row.id, style="id"), marks, Text(", ".join(row.failed_checks), style="bad")
        )
    return Group(header, table)


def table_view(report: RunTable) -> RenderableType:
    """Render runs side by side: metrics per config, then every scenario.

    Scenarios are grouped by set (training, test) when runs were limited to one.

    Args:
        report (RunTable): From :func:`~probelauf.comparing.reports.run_table`.

    Returns:
        RenderableType: The two tables.
    """
    r = report
    header = Text.assemble(("benchmark ", "muted"), (r.benchmark, "id"))
    metrics = _table()
    metrics.add_column("")
    for c in r.columns:
        metrics.add_column(c.label, justify="right")
    rows: list[tuple[str, list[Text]]] = [
        ("success rate", [_pct(c.metrics.success_rate, 0) for c in r.columns]),
        ("pass^k", [_pct(c.metrics.pass_k, 0) for c in r.columns]),
        ("errors", [_num(c.metrics.errors, "d") for c in r.columns]),
        ("steps/attempt", [_num(c.metrics.mean_steps, ".1f") for c in r.columns]),
        ("tokens/attempt", [_num(c.metrics.mean_tokens, ",.0f") for c in r.columns]),
        ("time/attempt (s)", [_num(c.metrics.mean_duration_s, ".1f") for c in r.columns]),
        ("cost", [_num(c.metrics.cost, ".4f") for c in r.columns]),
        ("runs", [Text(str(len(c.run_ids)), style="muted") for c in r.columns]),
    ]
    for label, cells in rows:
        metrics.add_row(label, *cells)
    parts: list[RenderableType] = [header, Text(), metrics]
    groups: list[tuple[str | None, list[TableRow]]] = []
    for split in ("train", "test", None):
        group = [s for s in r.scenarios if s.split == split]
        if group:
            groups.append((split, group))
    for split, group in groups:
        title = {"train": "training set", "test": "test set", None: "scenarios"}[split]
        if len(groups) == 1:
            title = "scenarios"
        table = _table()
        table.add_column(title)
        for c in r.columns:
            table.add_column(c.label, justify="right")
        for s in group:
            table.add_row(
                Text(s.id, style="id"),
                *[_cell(o) for o in s.cells],
            )
        parts += [Text(), table]
    for w in r.warnings:
        parts.append(Text(f"⚠ {w}", style="warn"))
    return Group(*parts)


def run_list_view(report: RunList) -> RenderableType:
    """Render runs as a table.

    Args:
        report (RunList): From :func:`~probelauf.comparing.reports.run_list`.

    Returns:
        RenderableType: The table, or a note that there are no runs.
    """
    if not report.runs:
        return Text("no runs", style="muted")
    table = _table(gap=1)
    for name, justify in (
        ("run", "left"),
        ("config", "left"),
        ("benchmark", "left"),
        ("env", "left"),
        ("k", "right"),
        ("success", "right"),
        ("pass^k", "right"),
        ("errors", "right"),
        ("", "left"),
    ):
        table.add_column(name, justify=justify, no_wrap=True)
    for run in report.runs:
        m = run.metrics
        table.add_row(
            Text(run.run_id, style="id"),
            run.config,
            _benchmark(run.benchmark, run.split),
            run.environment_version[:8],
            str(run.k),
            _pct(m.success_rate, 0),
            _pct(m.pass_k, 0),
            Text(str(m.errors), style="warn" if m.errors else "muted"),
            _state(run.state) if run.state != "complete" else "",
        )
    return table


def attempts_view(report: AttemptsReport) -> RenderableType:
    """Render attempts in detail: checks, conversation, tool calls, facts and state diff.

    Args:
        report (AttemptsReport): From :func:`~probelauf.comparing.reports.attempts_report`.

    Returns:
        RenderableType: One panel per attempt, or a note that none matched.
    """
    if not report.attempts:
        return Text("no matching attempts", style="muted")
    return Group(*(_attempt_panel(a) for a in report.attempts))


def _attempt_panel(a: AttemptReport) -> RenderableType:
    r, t = a.result, a.transcript
    head: list[RenderableType] = []
    if r.error:
        head.append(Text(f"⚠ {r.error_type or 'error'}: {r.error}", style="warn"))
    if r.usage is not None:
        u = r.usage
        cost = f", cost {u.cost:.4f}" if u.cost is not None else ""
        head.append(
            Text(
                f"{u.input_tokens:,} tokens in, {u.output_tokens:,} out, "
                f"{u.model_calls} model call(s){cost}",
                style="muted",
            )
        )
    checks = Table.grid(padding=(0, 1))
    checks.add_column(no_wrap=True)
    checks.add_column(overflow="fold")
    for check in r.checks:
        mark = Text("✓", style="good") if check.passed else Text("✗", style="bad")
        line = Text(check.name, style="" if check.passed else "bad")
        if check.detail:
            line.append(f": {check.detail}", style="muted" if check.passed else "")
        checks.add_row(mark, line)
    body = Table.grid(padding=(0, 2))
    body.add_column(no_wrap=True)
    body.add_column(overflow="fold")
    if t is None:
        body.add_row("", Text("(no transcript)", style="muted"))
    else:
        for message in t.history:
            for call in message.tool_calls:
                body.add_row(
                    Text("tool", style="muted"),
                    _tool_call(call.name, call.args, call.result, call.error, history=True),
                )
            who = "user" if message.role == "user" else "agent"
            body.add_row(
                Text(who, style="muted"),
                Text.assemble((message.content, "muted"), ("  (history)", "muted")),
            )
        body.add_row(Text("user", style="bold"), Text(t.opening_message))
        for call in t.tool_calls:
            body.add_row(
                Text("tool", style="muted"),
                _tool_call(call.name, call.args, call.result, call.error, history=False),
            )
        body.add_row(Text("reply", style="bold"), Text(t.reply if t.reply is not None else ""))
        if t.extracted_facts is not None:
            body.add_row(
                Text("facts", style="bold"), Text(shorten(to_json(t.extracted_facts), VALUE_CHARS))
            )
        if a.state_diff is not None:
            body.add_row(Text("state", style="bold"), _state_diff(a.state_diff))
    title = Text.assemble(
        (f"{r.scenario_id} #{r.repeat}", "id"),
        "  ",
        status(r.status),
        (f"  {r.duration_s:.1f}s", "muted"),
    )
    border = STATUS_STYLES.get(r.status, "muted")
    return Panel(
        Group(*head, checks, Text(), body), title=title, title_align="left", border_style=border
    )


def _tool_call(
    name: str, args: object, result: object, error: str | None, *, history: bool
) -> Text:
    outcome = (
        Text(f"error: {error}", style="warn")
        if error
        else Text(shorten(to_json(result), VALUE_CHARS), style="muted")
    )
    line = Text.assemble(
        (name, "muted" if history else "bold"),
        (f"({shorten(to_json(args), VALUE_CHARS)})", "muted"),
        " → ",
        outcome,
    )
    if history:
        line.append("  (history)", style="muted")
    return line


def _state_diff(diff: list[str]) -> RenderableType:
    if not diff:
        return Text("unchanged", style="muted")
    lines = Text()
    for n, line in enumerate(diff):
        style = "good" if line.startswith("+") else "bad" if line.startswith("-") else "warn"
        lines.append(("\n" if n else "") + line, style=style)
    return lines


def validation_view(report: ProjectValidation) -> RenderableType:
    """Render what ``validate`` found: errors, warnings, then the counts.

    Args:
        report (ProjectValidation): From :func:`~probelauf.project.validate.validate_project`.

    Returns:
        RenderableType: The findings.
    """
    findings = Table.grid()
    findings.add_column(no_wrap=True)
    findings.add_column()
    for symbol, style, messages in (("✗ ", "bad", report.errors), ("⚠ ", "warn", report.warnings)):
        for message in messages:
            findings.add_row(Text(symbol, style=style), Text(message, style=style))
    lines: list[RenderableType] = [findings] if findings.row_count else []
    counts = (
        f"{report.scenarios} scenario(s), {report.configs} config(s), "
        f"{report.benchmarks} benchmark(s)"
    )
    verdict = (
        Text("✓ ok", style="good")
        if report.ok
        else Text(f"✗ {len(report.errors)} error(s)", style="bad")
    )
    lines.append(Text.assemble(verdict, ("  " + counts, "muted")))
    return Group(*lines)


def release_view(manifest: Manifest, file: str) -> RenderableType:
    """Render a released benchmark.

    Args:
        manifest (Manifest): The new benchmark.
        file (str): Where its manifest was written, relative to the project.

    Returns:
        RenderableType: One line.
    """
    return Text.assemble(
        ("✓ released ", "good"),
        (manifest.name, "id"),
        f": {len(manifest.scenarios)} scenario(s), "
        f"environment {manifest.released_against_environment}",
        (f"  → {file}", "muted"),
    )


def draft_summary_view(summary: DraftRunSummary) -> RenderableType:
    """Render what one ``draft`` run did.

    Args:
        summary (DraftRunSummary): From :func:`~probelauf.drafting.pipeline.draft_traces`.

    Returns:
        RenderableType: The counts, failed traces and what to do next.
    """
    s = summary
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column()
    reasons = []
    if s.only is not None:
        reasons.append(f"{s.not_selected_only} not matching --only {s.only}")
    if s.limit is not None:
        reasons.append(f"{s.not_selected_limit} over --limit {s.limit}")
    passed = sum(1 for v in s.drafted.values() if v == "pass")
    grid.add_row("traces read", str(s.traces_read))
    grid.add_row(
        "not selected",
        f"{s.not_selected_only + s.not_selected_limit}"
        + (f" ({', '.join(reasons)})" if reasons else ""),
    )
    grid.add_row(
        "skipped",
        f"{s.skipped_processed} already processed, {s.skipped_no_feedback} without feedback, "
        f"{s.skipped_no_consent} without consent",
    )
    grid.add_row(
        "drafts written",
        Text.assemble(
            (str(len(s.drafted)), "good" if s.drafted else ""), f" ({passed} pass validation)"
        ),
    )
    grid.add_row("failed", Text(str(len(s.failed)), style="bad" if s.failed else ""))
    grid.add_row("drafter calls", str(s.attempts))
    parts: list[RenderableType] = [
        Panel(
            grid,
            title=Text("draft", style="title"),
            title_align="left",
            border_style="muted",
            expand=False,
        )
    ]
    if s.failed:
        failed = Table.grid()
        failed.add_column(no_wrap=True)
        failed.add_column()
        for trace, error in s.failed.items():
            failed.add_row(Text("✗ ", style="bad"), Text.assemble((trace, "id"), f": {error}"))
        parts.append(failed)
    if s.drafted:
        parts.append(
            Text("next: probelauf drafts, then approve or reject each draft", style="muted")
        )
    elif not s.failed:
        parts.append(Text("nothing to draft", style="muted"))
    return Group(*parts)


def draft_list_view(report: DraftList, project_parent: str) -> RenderableType:
    """Render the drafts waiting for review.

    Args:
        report (DraftList): From :func:`~probelauf.drafting.review.list_drafts`.
        project_parent (str): The folder that holds ``.probelauf/``, to show short paths.

    Returns:
        RenderableType: The table and where the evidence is, or a note that there are none.
    """
    if not report.drafts:
        return Text("no drafts", style="muted")
    table = _table()
    for name in ("draft", "archetype", "validation", "from"):
        table.add_column(name)
    for d in report.drafts:
        name = Text(d.id, style="id")
        if not d.valid:
            name.append("  (invalid YAML)", style="bad")
        table.add_row(name, d.archetype, status(d.validation), ", ".join(d.source_traces) or "–")
    example = report.drafts[0]
    review = str(example.review_file).removeprefix(project_parent).lstrip("/")
    hint = Text(
        f"evidence: one review file per draft, e.g. {review}\n"
        'next: probelauf approve ID, or probelauf reject ID --reason "…"',
        style="muted",
    )
    return Group(table, Padding(hint, (1, 0, 0, 0)))


def init_view(report: InitReport) -> RenderableType:
    """Render what ``init`` created and what to do next.

    Args:
        report (InitReport): The created project or copied example.

    Returns:
        RenderableType: The summary and the next steps.
    """
    lines: list[RenderableType] = []
    if report.example is not None:
        lines.append(
            Text.assemble(
                ("✓ copied example ", "good"),
                (report.example, "id"),
                f": {len(report.files)} file(s) into {report.root}",
            )
        )
    elif report.files:
        lines.append(Text.assemble(("✓ created ", "good"), (str(report.root), "id")))
    if report.skills:
        names = sorted({p.parent.name for p in report.skills if p.name == "SKILL.md"})
        lines.append(
            Text.assemble(
                ("✓ installed skills ", "good"), (", ".join(names), "id"), " into .claude/skills/"
            )
        )
    steps = [Text(f"  {n}. {step}", style="muted") for n, step in enumerate(report.next_steps, 1)]
    return Group(*lines, Text("next:", style="muted"), *steps)


def approve_view(report: ApproveReport) -> RenderableType:
    """Render an approved draft.

    Args:
        report (ApproveReport): The approved draft.

    Returns:
        RenderableType: One line.
    """
    return Text.assemble(
        ("✓ approved ", "good"), (report.draft_id, "id"), (f"  → {report.scenario}", "muted")
    )


def reject_view(report: RejectReport) -> RenderableType:
    """Render a rejected draft.

    Args:
        report (RejectReport): The rejected draft.

    Returns:
        RenderableType: One line.
    """
    line = Text.assemble(("✗ rejected ", "bad"), (report.draft_id, "id"))
    if report.redraft:
        line.append("  its trace is drafted again on the next probelauf draft", style="muted")
    return line


def optimization_view(report: OptimizationReport) -> RenderableType:
    """Render an optimization: the sets, every round, and the best candidate on the test set.

    Args:
        report (OptimizationReport): From :func:`~probelauf.optimizing.optimize.optimize`.

    Returns:
        RenderableType: The report.
    """
    r = report
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column()
    grid.add_row("optimization", Text(r.optimization_id, style="id"))
    grid.add_row("config", r.config)
    grid.add_row("benchmark", r.benchmark)
    grid.add_row("optimizer", r.optimizer)
    grid.add_row(
        "scenarios",
        f"{len(r.train_scenarios)} training, {len(r.test_scenarios)} test "
        f"(test_share {r.test_share:g}), k={r.k}",
    )
    baseline = r.baseline.metrics.success_rate if r.baseline else None
    grid.add_row("baseline", Text.assemble(_pct(baseline, 0), (" on the training set", "muted")))
    parts: list[RenderableType] = [
        Panel(
            grid,
            title=Text("optimize", style="title"),
            title_align="left",
            border_style="muted",
            expand=False,
        )
    ]
    if r.rounds:
        table = _table()
        for name, justify in (
            ("round", "right"),
            ("training", "right"),
            ("pass^k", "right"),
            ("", "left"),
            ("why", "left"),
        ):
            table.add_column(name, justify=justify)
        for x in r.rounds:
            mark = (
                Text("★ best", style="good")
                if x.round == r.best_round
                else Text("kept", style="good")
                if x.accepted
                else Text("–", style="muted")
            )
            table.add_row(str(x.round), _pct(x.success_rate, 0), _pct(x.pass_k, 0), mark, x.reason)
        parts += [Text(), table]
    if r.interrupted:
        parts += [Text(), Text("⚠ interrupted: the rounds so far are listed", style="warn")]
    if r.test is not None:
        parts += [
            Text(),
            Rule(Text(" test set: baseline → best ", style="title"), align="left", style="muted"),
            _verdict(r.test),
            Text(),
            _metrics_table(r.test.baseline.metrics, r.test.candidate.metrics),
        ]
        broke = r.test.of_class("broke")
        if broke:
            parts.append(Text.assemble(("broke  ", "bad"), ", ".join(s.id for s in broke)))
    elif not r.interrupted:
        parts += [Text(), Text("no candidate passed more than the baseline", style="muted")]
    for w in r.warnings:
        parts.append(Text(f"⚠ {w}", style="warn"))
    if r.proposed_config:
        parts += [
            Text(),
            Text.assemble(
                ("proposed config  ", "muted"),
                (r.proposed_config, "id"),
                ("  review it, then adopt it or delete it", "muted"),
            ),
        ]
    return Group(*parts)


def _numbers(m: MetricsReport) -> Text:
    return Text.assemble(
        ("success rate ", "muted"),
        _pct(m.success_rate, 0),
        ("  pass^k ", "muted"),
        _pct(m.pass_k, 0),
        ("  errors ", "muted"),
        Text(str(m.errors), style="warn" if m.errors else ""),
    )


def _usage(m: MetricsReport) -> Text | None:
    parts = [
        (label, value, fmt)
        for label, value, fmt in (
            ("steps/attempt", m.mean_steps, ".1f"),
            ("tokens/attempt", m.mean_tokens, ",.0f"),
            ("time/attempt (s)", m.mean_duration_s, ".1f"),
            ("cost", m.cost, ".4f"),
        )
        if value is not None
    ]
    if not parts:
        return None
    text = Text()
    for n, (label, value, fmt) in enumerate(parts):
        text.append(("  " if n else "") + f"{label} ", style="muted")
        text.append(format(value, fmt))
    return text


def _error_types(m: MetricsReport) -> Text:
    return Text(", ".join(f"{n}× {name}" for name, n in m.error_types.items()), style="warn")


def _state(state: str) -> Text:
    style = {"complete": "good", "interrupted": "warn", "unfinished": "warn"}[state]
    return Text(state, style=style)


def _counts(passed: int, valid: int) -> Text:
    style = "good" if valid and passed == valid else "bad" if valid and passed == 0 else "warn"
    return Text(f"pass {passed}/{valid}", style=style)


def _benchmark(benchmark: str, split: Split | None) -> str:
    """The benchmark name, with the scenario set if the run was limited to one."""
    return f"{benchmark} ({split})" if split else benchmark


def _pct(value: float | None, digits: int = 1) -> Text:
    return Text("–", style="muted") if value is None else Text(f"{value:.{digits}%}")


def _cell(o: OutcomeReport | None) -> Text:
    """One scenario in one column: ``2/3`` passed, ``+1 err`` for errors, ``–`` if not run."""
    if o is None:
        return Text("–", style="muted")
    valid = o.passed + o.failed
    style = "good" if valid and o.passed == valid else "bad" if valid and o.passed == 0 else "warn"
    text = Text(f"{o.passed}/{valid}", style=style if valid else "muted")
    if o.errors:
        text.append(f" +{o.errors} err", style="warn")
    return text


def _num(value: float | None, fmt: str) -> Text:
    return Text("–", style="muted") if value is None else Text(format(value, fmt))


def _pp(a: float | None, b: float | None) -> Text:
    """Change of a rate in percentage points; higher is better."""
    if a is None or b is None:
        return Text("")
    delta = round((b - a) * 100)
    return Text(f"{delta:+d} pp", style="good" if delta > 0 else "bad" if delta < 0 else "muted")


def _relative(a: float | None, b: float | None) -> Text:
    """Relative change of a cost-like number; lower is better."""
    if a is None or b is None or a == 0:
        return Text("")
    change = (b - a) / a
    return Text(
        f"{change:+.0%}", style="bad" if change > 0.005 else "good" if change < -0.005 else "muted"
    )
