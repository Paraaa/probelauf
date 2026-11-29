from pathlib import Path

import pytest

from probelauf import (
    Project,
    Result,
    StoreError,
    format_attempt,
    format_run,
    format_run_line,
    format_run_list,
    load_project,
    load_transcript,
    resolve_run,
    run,
)
from probelauf.comparing.report import error_types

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


def _quiet(_line: str) -> None:
    """Swallow progress lines."""


def test_resolve_run_by_id_and_by_config_at_benchmark(project: Project) -> None:
    first = run(project, "baseline", out=_quiet)
    second = run(project, "baseline", out=_quiet)

    assert resolve_run(project, first).info.run_id == first
    assert resolve_run(project, "baseline@draft").info.run_id == second
    with pytest.raises(StoreError, match="no complete run of config 'forbidden'"):
        resolve_run(project, "forbidden@draft")


def test_format_run_shows_metadata_and_statuses_per_scenario(project: Project) -> None:
    loaded = resolve_run(project, run(project, "forbidden", out=_quiet))

    text = format_run(loaded)

    assert text.startswith(f"run        {loaded.info.run_id} (complete)\nconfig     forbidden@")
    assert "success    0%  pass^k 0%  errors 0" in text
    assert text.endswith(f"{SCENARIO_ID}  fail fail  failed: tools_forbidden")


def test_format_run_line_and_list(project: Project) -> None:
    loaded = resolve_run(project, run(project, "baseline", out=_quiet))

    assert format_run_line(loaded) == (
        f"{loaded.info.run_id}: success rate 100%, pass^k 100%, 0 error(s)"
    )
    table = format_run_list([loaded]).splitlines()
    assert table[0].startswith("run ") and table[0].endswith("k success")
    assert table[1].startswith(loaded.info.run_id) and table[1].endswith("100%")
    assert format_run_list([]) == "no runs"


def test_format_attempt_shows_checks_and_transcript(project: Project) -> None:
    loaded = resolve_run(project, run(project, "forbidden", out=_quiet))
    result = loaded.results[0]
    transcript = load_transcript(project, loaded.info.run_id, result.scenario_id, result.repeat)

    text = format_attempt(result, transcript)

    assert text.startswith(f"=== {SCENARIO_ID} #1  fail  ")
    assert "  FAIL  tools_forbidden" in text
    assert "  tool:  send_reminder({}) → " in text
    assert text.endswith("\n")
    assert format_attempt(result, None).endswith("  (no transcript)\n")


def test_error_types_counts_errors_most_frequent_first() -> None:
    def result(repeat: int, error: str | None, error_type: str | None) -> Result:
        status = "pass" if error is None else "harness_error"
        return Result(
            scenario_id=SCENARIO_ID,
            scenario_version=1,
            repeat=repeat,
            status=status,
            error=error,
            error_type=error_type,
            duration_s=0,
        )

    results = [
        result(1, "ValueError: x", "AgentError"),
        result(2, None, None),
        result(3, "OSError: y", "ResetError"),
        result(4, "ValueError: z", "AgentError"),
        result(5, "old message", None),
    ]
    assert error_types(results) == "2× AgentError, 1× ResetError, 1× unknown"
    assert error_types(results[1:2]) == ""
    assert results[0].error_label == "AgentError: ValueError: x"
    assert results[4].error_label == "old message"
    assert results[1].error_label is None
