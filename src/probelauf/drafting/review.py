"""File-based review of drafted scenarios.

Each draft is two files in ``.probelauf/drafts/``: the scenario YAML, and a Markdown file
with the evidence a reviewer needs. ``approve`` moves the scenario to ``scenarios/``;
``reject`` records the reason in ``rejected.jsonl``, which the drafter reads as negative
examples. Both are plain files, so a review can also happen in a pull request.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import AwareDatetime, ConfigDict, Field, ValidationError

from probelauf._model import Model
from probelauf.core.adapters import ToolCall
from probelauf.core.scenario import Fixtures, Scenario, ScenarioError, dump_scenario, load_scenario
from probelauf.drafting.draft import DraftResult, render_trace
from probelauf.project.config import Project
from probelauf.project.store import Result, Transcript

REVIEW_SUFFIX = ".review.md"
"""Suffix of the evidence file next to each draft YAML."""

REJECTED_FILE = "rejected.jsonl"
"""Rejection log in the drafts directory, one JSON object per line."""

MAX_REJECTIONS_IN_PROMPT = 10
"""How many recent rejection reasons the drafter sees."""

ValidationStatus = Literal["pass", "fail", "error", "skipped"]
"""Outcome of a draft's validation runs against the policy config."""


class ReviewError(ValueError):
    """A draft is missing, invalid, or would overwrite an existing scenario."""


@dataclass(frozen=True)
class Validation:
    """The validation runs of one draft against the policy config.

    Attributes:
        status (ValidationStatus): ``pass`` if every run passed, ``fail`` if any failed,
            ``error`` if any had an environment or harness error, ``skipped`` if it couldn't
            run (see ``note``).
        config (str): Name of the policy config.
        results (list[Result]): One per run.
        transcripts (list[Transcript]): One per run.
        note (str | None): Why it was skipped.
    """

    status: ValidationStatus
    config: str
    results: list[Result]
    transcripts: list[Transcript]
    note: str | None = None


class Rejection(Model):
    """One rejected draft, as recorded in ``rejected.jsonl``.

    Attributes:
        id (str): Id of the rejected draft.
        source_traces (list[str]): The traces it was drafted from.
        reason (str): Why it was rejected; shown to the drafter as a negative example.
        redraft (bool): Whether its traces may be drafted again.
        rejected_at (datetime): When it was rejected.
    """

    id: str
    source_traces: list[str] = []
    reason: str = Field(min_length=1)
    redraft: bool = False
    rejected_at: AwareDatetime


class _ReviewMeta(Model):
    """The front matter of a review file, as far as :func:`list_drafts` reads it."""

    model_config = ConfigDict(extra="ignore")

    validation: str = "?"
    archetype: str = "?"


@dataclass(frozen=True)
class DraftInfo:
    """A draft waiting for review, as listed by :func:`list_drafts`.

    Attributes:
        id (str): Scenario id, also the file name.
        path (Path): The draft YAML.
        validation (str): Validation status from the review file, ``"?"`` if unknown.
        archetype (str): From the review file, ``"?"`` if unknown.
        source_traces (list[str]): From the scenario's ``origin``.
        valid (bool): Whether the YAML currently loads.
    """

    id: str
    path: Path
    validation: str
    archetype: str
    source_traces: list[str]
    valid: bool


def write_draft(project: Project, result: DraftResult, validation: Validation) -> Path:
    """Write a successful draft and its review file to the drafts directory.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.DraftSettings.drafts_dir`.
        result (DraftResult): A result with :attr:`~probelauf.drafting.draft.DraftResult.scenario`.
        validation (Validation): From the validation runs.

    Returns:
        Path: The draft YAML.

    Raises:
        ReviewError: The result has no scenario, or a draft with its id exists.
    """
    scenario, truth, proposal = result.scenario, result.truth, result.proposal
    if scenario is None or truth is None or proposal is None:
        raise ReviewError(f"trace {result.trace.id} has no successful draft to write")
    directory = project.draft.drafts_dir
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{scenario.id}.yaml"
    if path.exists():
        raise ReviewError(f"draft {path} already exists")
    path.write_text(dump_scenario(scenario), encoding="utf-8")
    (directory / f"{scenario.id}{REVIEW_SUFFIX}").write_text(
        _review_text(scenario, result, validation), encoding="utf-8"
    )
    return path


def list_drafts(project: Project) -> list[DraftInfo]:
    """List the drafts waiting for review, sorted by id.

    Args:
        project (Project): The project.

    Returns:
        list[DraftInfo]: One per draft YAML, also for drafts that no longer load.
    """
    directory = project.draft.drafts_dir
    drafts: list[DraftInfo] = []
    for path in sorted(directory.glob("*.yaml")) if directory.is_dir() else []:
        meta = _front_matter(directory / f"{path.stem}{REVIEW_SUFFIX}")
        try:
            scenario = load_scenario(path)
            sources, valid = (scenario.origin.source_traces if scenario.origin else []), True
        except ScenarioError:
            sources, valid = [], False
        drafts.append(
            DraftInfo(
                id=path.stem,
                path=path,
                validation=meta.validation,
                archetype=meta.archetype,
                source_traces=sources,
                valid=valid,
            )
        )
    return drafts


def approve(project: Project, draft_id: str) -> Path:
    """Validate a draft and move it to the scenarios directory.

    Args:
        project (Project): The project.
        draft_id (str): The draft's id.

    Returns:
        Path: The new scenario file.

    Raises:
        ReviewError: The draft is missing or invalid, its id doesn't match the file name,
            or a scenario with that id exists.
    """
    path = _draft_path(project, draft_id)
    try:
        scenario = load_scenario(path)
    except ScenarioError as e:
        raise ReviewError(f"draft {draft_id} is invalid, fix it first: {e}") from e
    if scenario.id != draft_id:
        raise ReviewError(f"{path} has id {scenario.id!r}; the file name must match the id")
    target = project.scenarios_dir / f"{draft_id}.yaml"
    if target.exists() or draft_id in _scenario_ids(project.scenarios_dir):
        raise ReviewError(f"a scenario with id {draft_id!r} already exists")
    project.scenarios_dir.mkdir(parents=True, exist_ok=True)
    path.rename(target)
    (path.parent / f"{draft_id}{REVIEW_SUFFIX}").unlink(missing_ok=True)
    return target


def reject(project: Project, draft_id: str, reason: str, redraft: bool = False) -> None:
    """Delete a draft and record why, for the drafter's next runs.

    Args:
        project (Project): The project.
        draft_id (str): The draft's id.
        reason (str): Why it's rejected, in a sentence the drafter can learn from.
        redraft (bool): Draft its trace again on the next ``probelauf draft``, with this
            reason in the prompt. Otherwise the trace counts as processed.

    Raises:
        ReviewError: The draft is missing or the reason is empty.
    """
    if not reason.strip():
        raise ReviewError("give a reason: it's shown to the drafter as a negative example")
    path = _draft_path(project, draft_id)
    try:
        scenario = load_scenario(path)
        sources = scenario.origin.source_traces if scenario.origin else []
    except ScenarioError:
        sources = []
    entry = Rejection(
        id=draft_id,
        source_traces=sources,
        reason=reason.strip(),
        redraft=redraft,
        rejected_at=datetime.now(UTC).replace(microsecond=0),
    )
    with (path.parent / REJECTED_FILE).open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")
    path.unlink()
    (path.parent / f"{draft_id}{REVIEW_SUFFIX}").unlink(missing_ok=True)


def load_rejections(project: Project) -> list[Rejection]:
    """Read ``rejected.jsonl``, oldest first.

    Args:
        project (Project): The project.

    Returns:
        list[Rejection]: One entry per rejection; empty if there's no file.

    Raises:
        ReviewError: A line isn't a valid :class:`Rejection`.
    """
    path = project.draft.drafts_dir / REJECTED_FILE
    if not path.is_file():
        return []
    entries: list[Rejection] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                entries.append(Rejection.model_validate_json(line))
            except ValidationError as e:
                raise ReviewError(f"{path}:{n}: {e}") from e
    return entries


def rejection_reasons(project: Project) -> list[str]:
    """Return the most recent rejection reasons, for the drafter prompt.

    Args:
        project (Project): The project.

    Returns:
        list[str]: At most :data:`MAX_REJECTIONS_IN_PROMPT` reasons, oldest first.
    """
    return [e.reason for e in load_rejections(project)][-MAX_REJECTIONS_IN_PROMPT:]


def rejection_reasons_by_trace(project: Project) -> dict[str, list[str]]:
    """Return the rejection reasons per source trace, for traces drafted again.

    Args:
        project (Project): The project.

    Returns:
        dict[str, list[str]]: Trace id to the reasons its drafts were rejected for, oldest
        first.
    """
    reasons: dict[str, list[str]] = {}
    for entry in load_rejections(project):
        for trace_id in entry.source_traces:
            reasons.setdefault(trace_id, []).append(entry.reason)
    return reasons


def processed_trace_ids(project: Project) -> set[str]:
    """Return the traces that already led to a scenario, a draft or a rejection.

    Args:
        project (Project): The project.

    Returns:
        set[str]: Trace ids from ``origin.source_traces`` in ``scenarios/`` and
        ``drafts/``, and from ``rejected.jsonl`` except rejections with ``redraft``. Files
        that don't load are ignored.
    """
    ids: set[str] = set()
    for directory in (project.scenarios_dir, project.draft.drafts_dir):
        for scenario in _lenient(directory):
            if scenario.origin:
                ids.update(scenario.origin.source_traces)
    for entry in load_rejections(project):
        if not entry.redraft:
            ids.update(entry.source_traces)
    return ids


def taken_ids(project: Project) -> set[str]:
    """Return the ids of all scenarios and drafts, valid or not (by file name and id).

    Args:
        project (Project): The project.

    Returns:
        set[str]: The ids.
    """
    ids: set[str] = set()
    for directory in (project.scenarios_dir, project.draft.drafts_dir):
        if directory.is_dir():
            ids.update(p.stem for p in directory.glob("*.y*ml"))
        ids.update(s.id for s in _lenient(directory))
    return ids


def _draft_path(project: Project, draft_id: str) -> Path:
    path = project.draft.drafts_dir / f"{draft_id}.yaml"
    if not path.is_file():
        raise ReviewError(f"no draft {draft_id!r} in {project.draft.drafts_dir}")
    return path


def _scenario_ids(directory: Path) -> set[str]:
    return {s.id for s in _lenient(directory)}


def _lenient(directory: Path) -> list[Scenario]:
    """Every scenario in ``directory`` that loads; broken files are skipped."""
    if not directory.is_dir():
        return []
    scenarios: list[Scenario] = []
    for path in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
        try:
            scenarios.append(load_scenario(path))
        except ScenarioError:
            continue
    return scenarios


def _front_matter(path: Path) -> _ReviewMeta:
    """The review file's front matter; defaults if it's missing or doesn't parse."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return _ReviewMeta()
    if not text.startswith("---\n"):
        return _ReviewMeta()
    block = text[4:].split("\n---\n", 1)[0]
    try:
        return _ReviewMeta.model_validate(yaml.safe_load(block))
    except (yaml.YAMLError, ValidationError):
        return _ReviewMeta()


# --- the review file -------------------------------------------------------------------


def _review_text(scenario: Scenario, result: DraftResult, validation: Validation) -> str:
    """The Markdown evidence for one draft."""
    assert result.truth is not None and result.proposal is not None
    truth, proposal, cut = result.truth, result.proposal, result.cut
    cut_turn = proposal.cut_turn
    assert cut_turn is not None, "an accepted proposal always has its cut_turn set"
    meta = {
        "id": scenario.id,
        "source_trace": result.trace.id,
        "cut_turn": cut_turn,
        "archetype": proposal.archetype,
        "validation": validation.status,
        "unchecked_facts": truth.unchecked_facts,
        "drafter": result.model,
        "attempts": result.attempts,
    }
    reason = cut.reason if cut.turn is not None else "picked by the drafter"
    lines = [
        "---",
        yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).rstrip(),
        "---",
        "",
        f"# Review: {scenario.id}",
        "",
        f"**{proposal.archetype}** drafted from trace `{result.trace.id}`, turn [{cut_turn}] "
        f"({reason}). Validation against `{validation.config}`: **{validation.status}**.",
        "",
        "## Drafter's reasoning",
        "",
        proposal.reasoning,
        "",
        "## Source trace",
        "",
        "```",
        _mark_cut(render_trace(result.trace), cut_turn),
        "```",
        "",
        "## Fixtures",
        "",
        *_fixture_lines(result),
        "",
        "## Reference calls, executed against the fixtures",
        "",
        *(_call_lines(truth.calls) or ["No tool calls: the agent should call nothing."]),
        "",
        "State change: " + ("none" if not truth.diff else ""),
        *[f"- `{line}`" for line in truth.diff],
        "",
        "## Expected outcome",
        "",
        "```yaml",
        yaml.safe_dump(
            scenario.expected.model_dump(mode="json", exclude_defaults=True),
            sort_keys=False,
            allow_unicode=True,
        ).rstrip(),
        "```",
        "",
    ]
    if truth.checked_facts:
        lines.append(
            "Found in the call results: " + ", ".join(f"`{f}`" for f in truth.checked_facts)
        )
    if truth.unchecked_facts:
        if truth.checked_facts:
            lines.append("")
        lines.append(
            "**Confirm by hand** (not derivable from the results): "
            + ", ".join(f"`{f}`" for f in truth.unchecked_facts)
        )
    lines += ["", f"## Validation against `{validation.config}`", ""]
    lines += _validation_lines(validation)
    if result.errors:
        lines += ["", "## Rejected attempts", ""]
        lines += [f"{n}. {e}" for n, e in enumerate(result.errors, 1)]
    lines += [
        "",
        "## Decide",
        "",
        "Edit the YAML if needed, then:",
        "",
        "```bash",
        f"probelauf approve {scenario.id}",
        f'probelauf reject {scenario.id} --reason "..."',
        "```",
        "",
    ]
    return "\n".join(lines)


def _fixture_lines(result: DraftResult) -> list[str]:
    """Which rows came from the trace and which the drafter added."""
    recorded = result.scaffold.fixtures if result.scaffold else {}
    added = result.proposal.extra_fixtures if result.proposal else {}

    def describe(fixtures: Fixtures) -> str:
        parts = [
            f"{table} " + ", ".join(str(r.get("id", "(row)")) for r in rows)
            for table, rows in fixtures.items()
            if rows
        ]
        return "; ".join(parts) or "none"

    return [
        f"- From the trace's tool results: {describe(recorded)}",
        f"- **Added by the drafter** (check these): {describe(added)}",
    ]


def _mark_cut(rendered: str, cut_turn: int) -> str:
    marker = f"[{cut_turn}] "
    return "\n".join(
        line + "   <-- turn under test" if line.startswith(marker) else line
        for line in rendered.splitlines()
    )


def _call_lines(calls: list[ToolCall]) -> list[str]:
    lines: list[str] = []
    for call in calls:
        outcome = f"error: {call.error}" if call.error else _json(call.result, 600)
        lines.append(f"- `{call.name}({_json(call.args, 200)})` → `{outcome}`")
    return lines


def _validation_lines(validation: Validation) -> list[str]:
    if validation.status == "skipped":
        return [f"Skipped: {validation.note}"]
    lines: list[str] = []
    for result, transcript in zip(validation.results, validation.transcripts, strict=True):
        lines.append(f"Run {result.repeat}: **{result.status}**")
        if result.error:
            lines.append(f"- error: {result.error}")
        for check in result.checks:
            if not check.passed:
                lines.append(f"- failed `{check.name}`: {check.detail}")
        for call in transcript.tool_calls:
            lines.append(f"- tool `{call.name}({_json(call.args, 200)})`")
        if transcript.reply is not None:
            lines.append(f"- reply: {transcript.reply}")
        lines.append("")
    return lines


def _json(value: Any, limit: int) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"
