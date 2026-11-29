import json
import re
from pathlib import Path

import pytest

from probelauf import (
    DRAFT,
    AgentTurn,
    Check,
    Result,
    RunWriter,
    Status,
    StoreError,
    ToolCall,
    Transcript,
    content_hash,
    latest_run,
    list_benchmarks,
    list_runs,
    load_benchmark,
    load_manifest,
    load_run,
    load_scenario,
    load_transcript,
    release,
)
from probelauf.project.config import AgentConfig, Project, load_project

EXAMPLE = Path(__file__).parent / "data" / "scenarios" / "example-001.yaml"
TOML = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
CONFIG = AgentConfig(name="baseline", data={"model": "m"}, sha256="c0ffee")


@pytest.fixture
def project(tmp_path: Path) -> Project:
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "scenarios" / "example-001.yaml").write_text(EXAMPLE.read_text())
    (dot / "scenarios" / "second.yaml").write_text(
        EXAMPLE.read_text().replace("invoice-payment-check-001", "second-scenario")
    )
    return load_project(tmp_path)


def _edit(project: Project, old: str, new: str, file: str = "example-001.yaml") -> None:
    path = project.scenarios_dir / file
    path.write_text(path.read_text().replace(old, new))


def _result(scenario_id: str = "s", repeat: int = 1, status: Status = "pass") -> Result:
    return Result(
        scenario_id=scenario_id,
        scenario_version=1,
        repeat=repeat,
        status=status,
        checks=[Check(name="max_steps", passed=status == "pass", detail="3 <= 6")],
        duration_s=1.5,
    )


# --- benchmarks ------------------------------------------------------------------------


def test_release_then_load_round_trip(project: Project) -> None:
    manifest = release(project, "v1", env_version="abc123")

    stored = json.loads((project.benchmarks_dir / "v1.json").read_text())
    assert stored["name"] == "v1" and stored["released_against_environment"] == "abc123"
    scenario = load_scenario(EXAMPLE)
    assert stored["scenarios"][0] == {
        "id": "invoice-payment-check-001",
        "version": 1,
        "sha256": content_hash(scenario),
    }
    assert load_manifest(project, "v1") == manifest
    assert [s.id for s in load_benchmark(project, "v1")] == [
        "invoice-payment-check-001",
        "second-scenario",
    ]
    assert load_benchmark(project, "v1")[0] == scenario
    assert list_benchmarks(project) == ["v1"]


def test_release_refuses_existing_name(project: Project) -> None:
    release(project, "v1", env_version="a")
    before = (project.benchmarks_dir / "v1.json").read_text()
    with pytest.raises(StoreError, match="already released"):
        release(project, "v1", env_version="b")
    assert (project.benchmarks_dir / "v1.json").read_text() == before


@pytest.mark.parametrize(("name", "match"), [(DRAFT, "reserved"), ("../x", "invalid")])
def test_release_rejects_bad_names(project: Project, name: str, match: str) -> None:
    with pytest.raises(StoreError, match=match):
        release(project, name, env_version="a")


def test_release_needs_scenarios(project: Project) -> None:
    for path in project.scenarios_dir.iterdir():
        path.unlink()
    with pytest.raises(StoreError, match="no scenarios"):
        release(project, "v1", env_version="a")


def test_edited_without_version_bump_is_rejected(project: Project) -> None:
    release(project, "v1", env_version="a")
    _edit(project, "status: paid", "status: open")
    with pytest.raises(StoreError, match="content changed without a version bump"):
        load_benchmark(project, "v1")


def test_bumped_without_release_is_rejected(project: Project) -> None:
    release(project, "v1", env_version="a")
    _edit(project, "version: 1", "version: 2")
    with pytest.raises(StoreError, match="version bumped — release a new benchmark"):
        load_benchmark(project, "v1")


def test_cosmetic_yaml_changes_keep_the_benchmark_valid(project: Project) -> None:
    release(project, "v1", env_version="a")
    _edit(project, "# The invoice scenario", "# A reworded comment about the invoice scenario")
    assert len(load_benchmark(project, "v1")) == 2


def test_unreleased_and_broken_scenarios_are_ignored(project: Project) -> None:
    release(project, "v1", env_version="a")
    (project.scenarios_dir / "new.yaml").write_text(
        EXAMPLE.read_text().replace("invoice-payment-check-001", "new-scenario")
    )
    (project.scenarios_dir / "wip.yaml").write_text("id: wip\nversion: [")

    assert [s.id for s in load_benchmark(project, "v1")] == [
        "invoice-payment-check-001",
        "second-scenario",
    ]


def test_missing_scenario_mentions_broken_files(project: Project) -> None:
    release(project, "v1", env_version="a")
    (project.scenarios_dir / "second.yaml").write_text("id: second-scenario\nversion: [")
    with pytest.raises(StoreError, match=r"'second-scenario' not found; unreadable.*second\.yaml"):
        load_benchmark(project, "v1")


def test_unknown_benchmark(project: Project) -> None:
    with pytest.raises(StoreError, match="benchmark 'v9' not found"):
        load_benchmark(project, "v9")
    assert list_benchmarks(project) == []


# --- runs ------------------------------------------------------------------------------


def test_run_written_with_run_writer_is_readable(project: Project) -> None:
    turn = AgentTurn(
        "Done.", [ToolCall(name="get_invoices", args={"customer_id": "C-1"}, result=[{"id": "I"}])]
    )
    snapshot = {"invoices": [{"id": "I", "status": "open"}]}

    with RunWriter(project.runs_dir, "v1", CONFIG, environment_version="env-1", k=2) as writer:
        writer.write(
            _result("s", 1),
            Transcript(
                scenario_id="s",
                repeat=1,
                opening_message="Hi",
                reply=turn.reply,
                tool_calls=turn.tool_calls,
                snapshot_before=snapshot,
                snapshot_after=snapshot,
            ),
        )
        writer.write(_result("s", 2, "error"))

    assert re.fullmatch(r"\d{8}-\d{6}-baseline-[0-9a-f]{4}", writer.run_id)
    run = load_run(project, writer.run_id)
    assert run.path == project.runs_dir / writer.run_id
    assert run.info.benchmark == "v1"
    assert (run.info.config.name, run.info.config.sha256) == ("baseline", "c0ffee")
    assert (run.info.environment_version, run.info.k) == ("env-1", 2)
    assert run.info.complete and run.info.finished_at is not None
    assert run.info.finished_at >= run.info.started_at
    assert run.results == [_result("s", 1), _result("s", 2, "error")]

    transcript = load_transcript(project, writer.run_id, "s", 1)
    assert transcript.tool_calls == [
        ToolCall(name="get_invoices", args={"customer_id": "C-1"}, result=[{"id": "I"}])
    ]
    assert transcript.snapshot_before == transcript.snapshot_after == snapshot
    with pytest.raises(StoreError, match="no transcript"):
        load_transcript(project, writer.run_id, "s", 2)


def test_ctrl_c_marks_the_run_interrupted_and_keeps_results(project: Project) -> None:
    writer = RunWriter(project.runs_dir, DRAFT, CONFIG, environment_version="e", k=1)

    def interrupted_run() -> None:
        with writer:
            writer.write(_result())
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        interrupted_run()

    run = load_run(project, writer.run_id)
    assert run.info.interrupted and not run.info.complete
    assert len(run.results) == 1


def test_closed_writer_rejects_results(project: Project) -> None:
    writer = RunWriter(project.runs_dir, DRAFT, CONFIG, environment_version="e", k=1)
    first = writer.close()
    assert writer.close() == first
    with pytest.raises(StoreError, match="closed"):
        writer.write(_result())


def test_latest_run_picks_the_newest_complete_match(project: Project) -> None:
    def make(config: str, benchmark: str, *, close: bool = True, interrupted: bool = False) -> str:
        writer = RunWriter(
            project.runs_dir,
            benchmark,
            AgentConfig(name=config, data={}, sha256="x"),
            environment_version="e",
            k=1,
        )
        if close:
            writer.close(interrupted=interrupted)
        return writer.run_id

    make("baseline", "v1")
    newest = make("baseline", "v1")
    make("baseline", "v2")
    make("candidate", "v1")
    make("baseline", "v1", interrupted=True)
    make("baseline", "v1", close=False)

    latest = latest_run(project, "baseline", "v1")
    assert latest is not None and latest.run_id == newest
    assert latest_run(project, "baseline", "v3") is None
    assert [i.run_id for i in list_runs(project)][1] == newest
    assert len(list_runs(project)) == 6


def test_list_runs_skips_unreadable_dirs(project: Project) -> None:
    (project.runs_dir / "junk").mkdir(parents=True)
    RunWriter(project.runs_dir, DRAFT, CONFIG, environment_version="e", k=1).close()
    assert len(list_runs(project)) == 1


def test_load_run_errors(project: Project) -> None:
    with pytest.raises(StoreError, match="not found"):
        load_run(project, "20260101-000000-x-0000")
    with pytest.raises(StoreError, match="invalid run id"):
        load_run(project, "../../etc")


def test_release_refuses_a_scenario_that_inaction_passes(project: Project) -> None:
    path = project.scenarios_dir / "example-001.yaml"
    weak = path.read_text().replace(
        "  answer_facts:\n    unpaid: [INV-1043]\n    all_paid: false\n", ""
    )
    path.write_text(weak)
    with pytest.raises(StoreError, match="can't release 'v1': invoice-payment-check-001: an agent"):
        release(project, "v1", env_version="a")
    assert list_benchmarks(project) == []
