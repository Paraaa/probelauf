import json
from pathlib import Path
from typing import Any

import pytest
from fakes import FAKE_TRACES_VAR, FIXTURES_FROM_HOOK, FakeDraftModel, FakeExtractor
from typer.testing import CliRunner

import probelauf.cli.app as cli
from probelauf import load_scenario
from probelauf.drafting.constants import REJECTED_FILE
from probelauf.drafting.events import (
    AttemptRejected,
    DraftEvent,
    DraftingStarted,
    DraftValidating,
    DraftWritten,
    TraceFailed,
    TraceStarted,
)
from probelauf.drafting.exceptions import ReviewError
from probelauf.drafting.pipeline import DraftRunSummary, draft_traces
from probelauf.drafting.review import (
    DraftList,
    approve,
    list_drafts,
    processed_trace_ids,
    reject,
    rejection_reasons,
)
from probelauf.project.config import Project, load_project
from probelauf.project.exceptions import ConfigError

TOML = """\
[adapters]
environment = "fakes:make_drafting_environment"
agent = "fakes:make_agent"
traces = "fakes:make_trace_source"

[draft]
policy_config = "baseline"
max_retries = 1
"""


def _trace(id: str, rating: str | None = "negative", consent: bool = True) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "role": "assistant",
        "content": "INV-1 and INV-2 are open.",
        "tool_calls": [{"name": "get_invoices", "args": {"customer_id": "C-1"}}],
    }
    if rating:
        answer["feedback"] = {"rating": rating}
    return {
        "id": id,
        "timestamp": "2026-10-14T09:30:00Z",
        "consent": consent,
        "turns": [{"role": "user", "content": "What is open since August?"}, answer],
    }


PROPOSAL: dict[str, Any] = {
    "reasoning": "The agent ignored the date window.",
    "slug": "open-since-august",
    "goal": "Know what's open",
    "archetype": "read_only",
    "reference_calls": [{"name": "get_invoices", "args": {"customer_id": "C-1"}}],
    "answer_facts": {"open": ["INV-1"], "all_paid": False},
    "extra_fixtures": {
        "customers": [{"id": "C-1", "name": "Mark Weber"}],
        "invoices": [
            {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-28", "status": "open"},
            {"id": "INV-2", "customer_id": "C-1", "date": "2026-07-10", "status": "open"},
        ],
    },
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "configs" / "baseline.yaml").write_text("default_reply: INV-1 is open.\n")
    traces = [
        _trace("t-1"),
        _trace("t-2", rating=None),
        _trace("t-3", consent=False),
        _trace("t-4", rating="positive"),
    ]
    (tmp_path / "traces.json").write_text(json.dumps(traces))
    monkeypatch.setenv(FAKE_TRACES_VAR, str(tmp_path / "traces.json"))
    monkeypatch.chdir(tmp_path)
    return load_project(tmp_path)


def _draft(
    project: Project, replies: list[Any], **kwargs: Any
) -> tuple[DraftRunSummary, FakeDraftModel, list[DraftEvent]]:
    events: list[DraftEvent] = []
    model = FakeDraftModel(replies)
    extractor = FakeExtractor({"open": ["INV-1"], "all_paid": False})
    ticks = iter(range(0, 10_000, 45))  # every clock reading is 45 s later
    summary = draft_traces(
        project,
        model,
        extractor=extractor,
        on_event=events.append,
        clock=lambda: float(next(ticks)),
        **kwargs,
    )
    return summary, model, events


def test_draft_writes_drafts_with_review_files(project: Project) -> None:
    summary, model, events = _draft(project, [PROPOSAL])

    assert summary.traces_read == 4
    assert (summary.skipped_no_consent, summary.skipped_no_feedback) == (1, 1)
    assert summary.drafted == {"open-since-august-001": "pass", "open-since-august-002": "pass"}
    assert summary.attempts == 2 and not summary.failed
    assert events == [
        DraftingStarted(traces=2, max_attempts=2),
        TraceStarted(1, "t-1", 1, "negative"),
        DraftValidating("t-1", "baseline"),
        DraftWritten("t-1", "open-since-august-001", 1, "pass", 45.0),
        TraceStarted(2, "t-4", 1, "positive"),
        DraftValidating("t-4", "baseline"),
        DraftWritten("t-4", "open-since-august-002", 1, "pass", 45.0),
    ]

    drafts_dir = project.draft.drafts_dir
    scenario = load_scenario(drafts_dir / "open-since-august-001.yaml")
    assert scenario.origin is not None and scenario.origin.source_traces == ["t-1"]
    assert scenario.expected.state_unchanged is True
    review = (drafts_dir / "open-since-august-001.review.md").read_text()
    assert review.startswith("---\nid: open-since-august-001\nsource_trace: t-1\n")
    assert "validation: pass" in review
    assert "[1] assistant (feedback: negative):   <-- turn under test" in review
    assert '- `get_invoices({"customer_id": "C-1"})` → `[{"id": "INV-1", "customer_id"' in review
    assert "**Confirm by hand** (not derivable from the results): `all_paid`" in review
    assert "- From the trace's tool results: none" in review
    assert (
        "- **Added by the drafter** (check these): customers C-1; invoices INV-1, INV-2" in review
    )
    assert "probelauf approve open-since-august-001" in review
    assert "INV-1 is open." in model.calls[0][1]["content"]  # the policy config

    assert (summary.not_selected_only, summary.not_selected_limit) == (0, 0)

    again, _, events = _draft(project, [PROPOSAL])
    assert again.skipped_processed == 2 and again.drafted == {} and events == []


def test_failed_drafts_are_reported_and_not_written(project: Project) -> None:
    summary, model, events = _draft(project, ["not json"], only="t-1")
    assert summary.drafted == {} and len(model.calls) == 2
    assert "isn't valid JSON" in summary.failed["t-1"]
    error = "the reply isn't valid JSON: Expecting value: line 1 column 1 (char 0)"
    assert events[1:] == [
        TraceStarted(1, "t-1", 1, "negative"),
        AttemptRejected("t-1", 1, error),
        AttemptRejected("t-1", 2, error),
        TraceFailed("t-1", 2, error, 45.0),
    ]
    assert list_drafts(project) == []


def test_validation_fails_when_the_policy_config_fails(project: Project) -> None:
    (project.configs_dir / "baseline.yaml").write_text("tool_calls: [send_reminder]\n")
    summary, _, _ = _draft(project, [PROPOSAL], limit=1)
    assert summary.drafted == {"open-since-august-001": "fail"}
    review = (project.draft.drafts_dir / "open-since-august-001.review.md").read_text()
    assert "Run 1: **fail**" in review and "failed `tools_forbidden`" in review


def test_approve_and_reject(project: Project) -> None:
    _draft(project, [PROPOSAL])
    first, second = (d.id for d in list_drafts(project))

    path = approve(project, first)
    assert path == project.scenarios_dir / f"{first}.yaml" and load_scenario(path).id == first
    assert not (project.draft.drafts_dir / f"{first}.review.md").exists()

    with pytest.raises(ReviewError, match="give a reason"):
        reject(project, second, " ")
    reject(project, second, "Positive trace, but the scenario only repeats the first one.")
    assert list_drafts(project) == []
    entry = json.loads((project.draft.drafts_dir / REJECTED_FILE).read_text())
    assert (entry["id"], entry["source_traces"]) == (second, ["t-4"])
    assert rejection_reasons(project) == [
        "Positive trace, but the scenario only repeats the first one."
    ]
    assert processed_trace_ids(project) == {"t-1", "t-4"}

    with pytest.raises(ReviewError, match="no draft"):
        approve(project, first)


def test_redraft_drafts_the_trace_again_with_the_reason(project: Project) -> None:
    _draft(project, [PROPOSAL], only="t-1")
    reject(project, "open-since-august-001", "The date window is wrong.", redraft=True)
    assert "t-1" not in processed_trace_ids(project)

    summary, model, _ = _draft(project, [PROPOSAL], only="t-1")

    assert list(summary.drafted) == ["open-since-august-001"]
    prompt = model.calls[0][1]["content"]
    assert "## This trace was drafted before, and the draft was rejected" in prompt
    reject(project, "open-since-august-001", "Still wrong.")
    assert "t-1" in processed_trace_ids(project)


def test_rejections_reach_the_next_prompt(project: Project) -> None:
    _draft(project, [PROPOSAL], only="t-1")
    reject(project, "open-since-august-001", "Fixtures are too large.")
    _, model, _ = _draft(project, [PROPOSAL], only="t-4")
    assert "- Fixtures are too large." in model.calls[0][1]["content"]


def test_approve_refuses_invalid_or_duplicate_drafts(project: Project) -> None:
    _draft(project, [PROPOSAL], only="t-1")
    draft = project.draft.drafts_dir / "open-since-august-001.yaml"
    text = draft.read_text()

    draft.write_text(text.replace("version: 1", "version: zero"))
    with pytest.raises(ReviewError, match="is invalid, fix it first"):
        approve(project, "open-since-august-001")
    assert not list_drafts(project)[0].valid

    draft.write_text(text)
    (project.scenarios_dir / "other.yaml").write_text(text)
    with pytest.raises(ReviewError, match="already exists"):
        approve(project, "open-since-august-001")


def test_drafting_needs_policy_and_drafting_environment(project: Project) -> None:
    toml = project.root / "probelauf.toml"
    toml.write_text(TOML.replace('policy_config = "baseline"\n', ""))
    with pytest.raises(ConfigError, match="drafting needs a policy"):
        _draft(load_project(project.root), [PROPOSAL])

    toml.write_text(TOML.replace("fakes:make_drafting_environment", "fakes:make_environment"))
    with pytest.raises(ConfigError, match="implement describe"):
        _draft(load_project(project.root), [PROPOSAL])


def test_cli_draft_review_cycle(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_draft_model", lambda _: FakeDraftModel([PROPOSAL]))
    monkeypatch.setenv("PROBELAUF_EXTRACTOR_MODEL", "")
    runner = CliRunner()

    drafted = runner.invoke(cli.app, ["draft", "--limit", "1", "-f", "json"])
    assert drafted.exit_code == 0, drafted.output
    summary = DraftRunSummary.model_validate_json(drafted.stdout)
    assert summary.drafted == {"open-since-august-001": "skipped"}
    assert "✓ open-since-august-001" in drafted.stderr  # progress on stderr

    listed = DraftList.model_validate_json(runner.invoke(cli.app, ["drafts", "-f", "json"]).stdout)
    [draft] = listed.drafts
    assert (draft.id, draft.archetype, draft.validation) == (
        "open-since-august-001",
        "read_only",
        "skipped",
    )
    assert (draft.source_traces, draft.valid) == (["t-1"], True)
    assert draft.review_file.name == "open-since-august-001.review.md"
    text = runner.invoke(cli.app, ["drafts"]).stdout
    assert "open-since-august-001" in text and "review.md" in text

    assert runner.invoke(cli.app, ["validate"]).exit_code == 0
    approved = runner.invoke(cli.app, ["approve", "open-since-august-001", "-f", "json"])
    assert json.loads(approved.stdout) == {
        "draft_id": "open-since-august-001",
        "scenario": ".probelauf/scenarios/open-since-august-001.yaml",
    }
    missing = runner.invoke(cli.app, ["reject", "nope", "--reason", "x"])
    assert missing.exit_code == 1 and missing.stderr.startswith("error: no draft 'nope'")
    assert runner.invoke(cli.app, ["drafts"]).stdout.strip() == "no drafts"


def test_cli_draft_without_drafter_model(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROBELAUF_DRAFTER_MODEL", raising=False)
    result = CliRunner().invoke(cli.app, ["draft"])
    assert result.exit_code == 1
    assert "drafting needs a model: set PROBELAUF_DRAFTER_MODEL" in result.stderr


def test_summary_accounts_for_only_and_limit(project: Project) -> None:
    summary, _, _ = _draft(project, [PROPOSAL], only="t-[12]", limit=0)
    assert (summary.not_selected_only, summary.not_selected_limit) == (1, 1)
    assert (summary.skipped_processed, summary.skipped_no_feedback) == (0, 1)
    assert summary.skipped_no_consent == 1


def test_an_environment_that_builds_fixtures_supplies_them(project: Project) -> None:
    toml = project.root / "probelauf.toml"
    toml.write_text(
        TOML.replace("fakes:make_drafting_environment", "fakes:make_fixture_building_environment")
    )
    project = load_project(project.root)
    proposal = {k: v for k, v in PROPOSAL.items() if k != "extra_fixtures"}
    summary, _, _ = _draft(project, [proposal], only="t-1")
    assert list(summary.drafted) == ["open-since-august-001"] and not summary.failed
    scenario = load_scenario(project.draft.drafts_dir / "open-since-august-001.yaml")
    assert scenario.fixtures == FIXTURES_FROM_HOOK
    review = (project.draft.drafts_dir / "open-since-august-001.review.md").read_text()
    assert "- From the trace's tool results: customers C-1; invoices INV-1, INV-2" in review
