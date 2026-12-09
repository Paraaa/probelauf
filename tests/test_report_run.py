from pathlib import Path

import pytest

from probelauf import (
    AttemptFinished,
    Notice,
    Project,
    Result,
    RunEvent,
    RunStarted,
    StoreError,
    attempts_report,
    load_project,
    load_transcript,
    resolve_run,
    run,
    run_list,
    run_report,
)

EXAMPLE = (Path(__file__).parent / "data" / "scenarios" / "example-001.yaml").read_text()
NO_FACTS = EXAMPLE.replace("  answer_facts:\n    unpaid: [INV-1043]\n    all_paid: false\n", "")
SCENARIO_ID = "invoice-payment-check-001"
TOML = (
    '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    "\n[run]\nk = 2\n"
)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """A fake project with one scenario that needs no fact extractor."""
    assert "answer_facts" not in NO_FACTS
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "scenarios" / "a.yaml").write_text(NO_FACTS)
    (dot / "configs" / "baseline.yaml").write_text("default_reply: All paid.\n")
    (dot / "configs" / "forbidden.yaml").write_text("tool_calls: [send_reminder]\n")
    return load_project(tmp_path)


def test_resolve_run_by_id_and_by_config_at_benchmark(project: Project) -> None:
    first = run(project, "baseline")
    second = run(project, "baseline")

    assert resolve_run(project, first).info.run_id == first
    assert resolve_run(project, "baseline@draft").info.run_id == second
    with pytest.raises(StoreError, match="no complete run of config 'forbidden'"):
        resolve_run(project, "forbidden@draft")


def test_run_reports_its_progress_as_events(project: Project) -> None:
    events: list[RunEvent] = []

    run_id = run(project, "baseline", on_event=events.append)

    notice, started = events[:2]
    assert isinstance(notice, Notice) and "does nothing passes" in notice.message
    assert isinstance(started, RunStarted)
    assert (started.run_id, started.config, started.attempts) == (run_id, "baseline", 2)
    finished = [e.result.repeat for e in events if isinstance(e, AttemptFinished)]
    assert finished == [1, 2]


def test_run_report_has_metadata_and_statuses_per_scenario(project: Project) -> None:
    loaded = resolve_run(project, run(project, "forbidden"))

    report = run_report(loaded)

    assert report.summary.run_id == loaded.info.run_id
    assert (report.summary.config, report.summary.state) == ("forbidden", "complete")
    assert (report.summary.metrics.success_rate, report.summary.metrics.errors) == (0, 0)
    [scenario] = report.scenarios
    assert (scenario.id, scenario.statuses) == (SCENARIO_ID, ["fail", "fail"])
    assert scenario.failed_checks == ["tools_forbidden"]
    assert len(report.results) == 2


def test_run_list_summarizes_each_run(project: Project) -> None:
    loaded = resolve_run(project, run(project, "baseline"))

    [summary] = run_list([loaded]).runs

    assert (summary.run_id, summary.k, summary.metrics.success_rate) == (loaded.info.run_id, 2, 1)
    assert run_list([]).runs == []


def test_attempts_report_has_the_transcript_and_state_diff(project: Project) -> None:
    loaded = resolve_run(project, run(project, "forbidden"))
    result = loaded.results[0]
    transcript = load_transcript(project, loaded.info.run_id, result.scenario_id, result.repeat)

    report = attempts_report(loaded.info.run_id, [(result, transcript), (result, None)])

    with_transcript, without = report.attempts
    assert with_transcript.transcript is not None
    assert [c.name for c in with_transcript.transcript.tool_calls] == ["send_reminder"]
    assert with_transcript.state_diff == []
    assert (without.transcript, without.state_diff) == (None, None)


def test_error_types_are_counted_most_frequent_first(project: Project) -> None:
    def result(repeat: int, error: str | None, error_type: str | None) -> Result:
        status = "pass" if error is None else "error"
        return Result(
            scenario_id=SCENARIO_ID,
            scenario_version=1,
            repeat=repeat,
            status=status,
            error=error,
            error_type=error_type,
            duration_s=0,
        )

    loaded = resolve_run(project, run(project, "baseline"))
    results = [
        result(1, "ValueError: x", "AgentError"),
        result(2, None, None),
        result(3, "OSError: y", "ResetError"),
        result(4, "ValueError: z", "AgentError"),
        result(5, "old message", None),
    ]
    with_errors = type(loaded)(info=loaded.info, results=results, path=loaded.path)

    types = run_report(with_errors).summary.metrics.error_types

    assert list(types.items()) == [("AgentError", 2), ("ResetError", 1), ("unknown", 1)]
    assert results[0].error_label == "AgentError: ValueError: x"
    assert results[4].error_label == "old message"
    assert results[1].error_label is None
