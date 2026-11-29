import json
import re
from pathlib import Path
from typing import cast

import pytest
from typer.testing import CliRunner, Result

from probelauf import GateReport
from probelauf.cli import app
from probelauf.project.exceptions import ConfigError

EXAMPLE = (Path(__file__).parent / "data" / "scenarios" / "example-001.yaml").read_text()
NO_FACTS = EXAMPLE.replace("  answer_facts:\n    unpaid: [INV-1043]\n    all_paid: false\n", "")
SCENARIO_ID = "invoice-payment-check-001"
TOML = (
    '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    "\n[run]\nk = 2\n"
)

runner = CliRunner()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake project in ``tmp_path``, which is also the working directory."""
    assert "answer_facts" not in NO_FACTS
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "scenarios" / "a.yaml").write_text(NO_FACTS)
    (dot / "configs" / "baseline.yaml").write_text("default_reply: All paid.\n")
    (dot / "configs" / "forbidden.yaml").write_text("tool_calls: [send_reminder]\n")
    (dot / "configs" / "wasteful.yaml").write_text(
        "tool_calls: " + str(["get_invoices"] * 7) + "\n"
    )
    monkeypatch.chdir(tmp_path)
    for var in ("PROBELAUF_EXTRACTOR_MODEL", "PROBELAUF_EXTRACTOR_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def _cli(*args: str) -> Result:
    return runner.invoke(app, list(args))


def _run_id(output: str) -> str:
    match = re.search(r"^(\d{8}-\d{6}-[\w.-]+-[0-9a-f]{4}): success", output, re.MULTILINE)
    assert match, output
    return cast(str, match.group(1))


# --- validate --------------------------------------------------------------------------


def test_validate_ok(project: Path) -> None:
    result = _cli("validate")
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "1 scenario(s), 3 config(s), 0 benchmark(s): ok"


def test_validate_reports_every_error(project: Path) -> None:
    dot = project / ".probelauf"
    (dot / "scenarios" / "broken.yaml").write_text("id: broken\nversion: [")
    (dot / "scenarios" / "copy.yaml").write_text(NO_FACTS)
    (dot / "configs" / "bad.yaml").write_text("- not a mapping\n")
    (dot / "probelauf.toml").write_text(TOML.replace("fakes:make_agent", "fakes:missing"))

    result = _cli("validate")

    assert result.exit_code == 1
    assert "broken.yaml" in result.output
    assert f"copy.yaml: duplicate scenario id '{SCENARIO_ID}'" in result.output
    assert "bad.yaml: expected a mapping" in result.output
    assert "has no attribute 'missing'" in result.output
    assert result.output.strip().endswith("4 error(s)")


def test_validate_warns_about_stale_benchmarks(project: Path) -> None:
    assert _cli("release", "v1").exit_code == 0
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(scenario.read_text().replace("version: 1", "version: 2"))

    result = _cli("validate")

    assert result.exit_code == 0
    assert "warning  benchmark 'v1'" in result.output and "can no longer be run" in result.output


# --- release and run -------------------------------------------------------------------


def test_release(project: Path) -> None:
    result = _cli("release", "v1")
    assert result.exit_code == 0, result.output
    assert "released v1: 1 scenario(s), environment fake-1" in result.output
    assert (project / ".probelauf" / "benchmarks" / "v1.json").is_file()

    again = _cli("release", "v1")
    assert again.exit_code == 1
    manifest = project / ".probelauf" / "benchmarks" / "v1.json"
    assert again.output.strip() == f"error: benchmark 'v1' is already released ({manifest})"


def test_run_draft(project: Path) -> None:
    result = _cli("run", "--config", "baseline")
    assert result.exit_code == 0, result.output
    assert f"{SCENARIO_ID} #1  pass" in result.output
    assert f"{SCENARIO_ID} #2  pass" in result.output
    assert "success rate 100%, pass^k 100%, 0 error(s)" in result.output


def test_run_benchmark_with_k_and_only(project: Path) -> None:
    _cli("release", "v1")
    result = _cli("run", "-c", "wasteful", "-b", "v1", "-k", "1", "--only", "invoice-*")
    assert result.exit_code == 0, result.output
    assert f"{SCENARIO_ID} #1  fail" in result.output and "failed: max_steps" in result.output
    assert f"{SCENARIO_ID} #2" not in result.output

    nothing = _cli("run", "-c", "baseline", "--only", "nope-*")
    assert (nothing.exit_code, nothing.output.strip()) == (1, "error: no scenarios match 'nope-*'")


def test_run_errors_are_one_line(project: Path) -> None:
    unknown = _cli("run", "-c", "nope")
    assert unknown.exit_code == 1
    assert unknown.output.startswith("error: config 'nope' not found")
    assert "Traceback" not in unknown.output

    (project / ".probelauf" / "scenarios" / "a.yaml").write_text(EXAMPLE)
    no_extractor = _cli("run", "-c", "baseline")
    assert no_extractor.exit_code == 1
    assert "PROBELAUF_EXTRACTOR_MODEL" in no_extractor.output


def test_debug_shows_the_exception(project: Path) -> None:
    result = runner.invoke(app, ["--debug", "run", "-c", "nope"])
    assert isinstance(result.exception, ConfigError)


def test_missing_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = _cli("runs")
    assert result.exit_code == 1
    assert result.output.startswith("error: no .probelauf/probelauf.toml found")


def test_project_option(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    import os

    os.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert _cli("--project", str(project), "validate").exit_code == 0


# --- runs, compare, gate, show ---------------------------------------------------------


def test_runs_lists_and_filters(project: Path) -> None:
    assert _cli("runs").output.strip() == "no runs"
    _cli("release", "v1")
    base = _run_id(_cli("run", "-c", "baseline", "-b", "v1").output)
    waste = _run_id(_cli("run", "-c", "wasteful").output)

    result = _cli("runs")
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0].split() == ["run", "config", "benchmark", "env", "k", "success"]
    assert lines[1].split() == [base, "baseline", "v1", "fake-1", "2", "100%"]
    assert lines[2].split() == [waste, "wasteful", "draft", "fake-1", "2", "0%"]

    only = _cli("runs", "--benchmark", "v1").output
    assert base in only and waste not in only


def test_compare_resolves_config_at_benchmark(project: Path) -> None:
    _cli("release", "v1")
    _cli("run", "-c", "baseline", "-b", "v1")
    newest = _run_id(_cli("run", "-c", "baseline", "-b", "v1").output)
    waste = _run_id(_cli("run", "-c", "wasteful", "-b", "v1").output)

    result = _cli("compare", "baseline@v1", waste)

    assert result.exit_code == 0, result.output
    assert result.output.startswith(f"baseline   {newest}")
    assert f"candidate  {waste}" in result.output
    assert "broke (1)" in result.output and "max_steps: 7 > 6" in result.output
    assert "decision   1 review" in result.output

    missing = _cli("compare", "nope@v1", waste)
    assert missing.exit_code == 1
    assert missing.output.strip() == "error: no complete run of config 'nope' on benchmark 'v1'"


@pytest.mark.parametrize(
    ("candidate", "code"),
    [("baseline", 0), ("wasteful", 1), ("forbidden", 2)],
)
def test_gate_exit_codes(project: Path, candidate: str, code: int) -> None:
    _cli("release", "v1")
    _cli("run", "-c", "baseline", "-b", "v1")
    if candidate != "baseline":
        _cli("run", "-c", candidate, "-b", "v1")

    result = _cli("gate", "baseline@v1", f"{candidate}@v1")

    assert result.exit_code == code, result.output
    assert f"decision   {code} " in result.output


def test_gate_invalid_exit_codes(project: Path) -> None:
    a = _run_id(_cli("run", "-c", "baseline").output)
    b = _run_id(_cli("run", "-c", "wasteful").output)

    drafts = _cli("gate", a, b)
    assert drafts.exit_code == 3
    assert "draft runs can't be compared" in drafts.output

    unresolved = _cli("gate", "baseline@v9", b)
    assert unresolved.exit_code == 3
    assert unresolved.output.startswith("error: no complete run")


def test_show_summary_and_scenario(project: Path) -> None:
    run_id = _run_id(_cli("run", "-c", "forbidden").output)

    summary = _cli("show", run_id)
    assert summary.exit_code == 0, summary.output
    assert f"run        {run_id} (complete)" in summary.output
    assert "benchmark  draft" in summary.output
    assert f"{SCENARIO_ID}  fail fail  failed: tools_forbidden" in summary.output

    detail = _cli("show", "forbidden@draft", SCENARIO_ID)
    assert detail.exit_code == 0, detail.output
    assert f"=== {SCENARIO_ID} #1  fail" in detail.output
    assert "  FAIL  tools_forbidden: send_reminder({})" in detail.output
    assert "  pass  max_steps: 1 ≤ 6" in detail.output
    assert "  user:  Did Mark Weber pay" in detail.output
    assert "  tool:  send_reminder({}) → null" in detail.output
    assert "  state: unchanged" in detail.output

    wrong = _cli("show", run_id, "nope")
    assert wrong.exit_code == 1 and "isn't in run" in wrong.output


def test_show_filters_attempts(project: Path) -> None:
    passing = _run_id(_cli("run", "-c", "baseline").output)
    failing = _run_id(_cli("run", "-c", "forbidden", "-k", "3").output)

    only_second = _cli("show", failing, SCENARIO_ID, "--repeat", "2")
    assert only_second.exit_code == 0, only_second.output
    assert [line for line in only_second.output.splitlines() if line.startswith("===")] == [
        f"=== {SCENARIO_ID} #2  fail  0.0s"
    ]

    all_failed = _cli("show", failing, "--failed")
    headers = [line.split()[2] for line in all_failed.output.splitlines() if line.startswith("===")]
    assert headers == ["#1", "#2", "#3"]

    assert _cli("show", passing, "--failed").output.strip() == "no matching attempts"


def test_show_prints_the_history(project: Path) -> None:
    history = (
        "user:\n  history:\n"
        '    - { role: user, content: "Did Mark pay?" }\n'
        '    - { role: assistant, content: "Which Mark?" }\n'
    )
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(NO_FACTS.replace("user:\n", history, 1))

    run_id = _run_id(_cli("run", "-c", "baseline", "-k", "1").output)
    detail = _cli("show", run_id, SCENARIO_ID)

    assert detail.exit_code == 0, detail.output
    assert "  user:  Did Mark pay?   (history)\n  agent: Which Mark?   (history)\n" in detail.output
    assert "  user:  Did Mark Weber pay" in detail.output


def test_show_prints_the_tool_calls_in_the_history(project: Path) -> None:
    history = (
        "user:\n  history:\n"
        '    - { role: user, content: "Did Mark pay?" }\n'
        "    - role: assistant\n"
        '      content: "Which Mark?"\n'
        "      tool_calls:\n"
        "        - { name: find_customers, args: { name: Mark }, result: [{ id: C-1 }] }\n"
    )
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(NO_FACTS.replace("user:\n", history, 1))

    run_id = _run_id(_cli("run", "-c", "baseline", "-k", "1").output)
    detail = _cli("show", run_id, SCENARIO_ID)

    assert detail.exit_code == 0, detail.output
    assert (
        '  tool:  find_customers({"name": "Mark"}) → [{"id": "C-1"}]   (history)\n'
        "  agent: Which Mark?   (history)\n"
    ) in detail.output


def _history_scenario(project: Path, result: str) -> None:
    history = (
        "user:\n  history:\n"
        '    - { role: user, content: "Did Mark pay?" }\n'
        "    - role: assistant\n"
        '      content: "Two are open."\n'
        "      tool_calls:\n"
        f"        - {{ name: get_invoices, args: {{ customer_id: C-1182 }}, result: {result} }}\n"
    )
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(NO_FACTS.replace("user:\n", history, 1))


def test_validate_env_needs_a_drafting_environment(project: Path) -> None:
    _history_scenario(project, "[]")
    assert _cli("validate").exit_code == 0

    result = _cli("validate", "--env")

    assert result.exit_code == 1
    assert "--env needs describe() and call_tool() (DraftingEnvironment)" in result.output


def test_validate_env_reports_history_calls_the_fixtures_contradict(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(
        toml.read_text().replace("fakes:make_environment", "fakes:make_drafting_environment")
    )
    _history_scenario(project, "[]")

    result = _cli("validate", "--env")

    assert result.exit_code == 1
    assert re.search(
        r"a\.yaml: history\[1\]\.tool_calls\[0\] get_invoices\(.*\) recorded \[\]", result.output
    )


# --- output formats --------------------------------------------------------------------


def test_gate_json_validates_against_the_report_model(project: Path) -> None:
    _cli("release", "v1")
    _cli("run", "-c", "baseline", "-b", "v1")
    _cli("run", "-c", "forbidden", "-b", "v1")

    result = _cli("gate", "baseline@v1", "forbidden@v1", "--format", "json")

    assert result.exit_code == 2, result.output
    report = GateReport.model_validate_json(result.output)
    assert (report.decision.code, report.decision.name) == (2, "block")
    (scenario,) = report.scenarios
    assert scenario.id == SCENARIO_ID and scenario.cls == "broke"
    assert {a.run for a in scenario.failed_attempts} == {"candidate"}
    assert '"class": "broke"' in result.output


def test_gate_markdown_is_a_pr_comment(project: Path) -> None:
    _cli("release", "v1")
    _cli("run", "-c", "baseline", "-b", "v1")
    _cli("run", "-c", "forbidden", "-b", "v1")

    result = _cli("compare", "baseline@v1", "forbidden@v1", "-f", "md")

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "## Probelauf gate: block (2)"
    assert "### Broke (1)" in lines
    assert f"| `{SCENARIO_ID}` | 2/2 pass | 0/2 pass | tools_forbidden |" in lines


def test_show_json(project: Path) -> None:
    run_id = _run_id(_cli("run", "-c", "forbidden").output)

    summary = json.loads(_cli("show", run_id, "--format", "json").output)
    assert summary["info"]["run_id"] == run_id and len(summary["results"]) == 2

    attempts = json.loads(_cli("show", run_id, SCENARIO_ID, "-r", "1", "-f", "json").output)
    assert len(attempts) == 1
    assert attempts[0]["result"]["status"] == "fail"
    assert attempts[0]["transcript"]["tool_calls"][0]["name"] == "send_reminder"


def test_the_published_schema_matches_the_report_model() -> None:
    published = Path(__file__).parent.parent / "docs" / "public" / "schema" / "gate-report.json"
    schema = GateReport.model_json_schema(by_alias=True, mode="serialization")
    assert json.loads(published.read_text()) == schema, "regenerate docs/public/schema"
