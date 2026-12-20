import json
import re
from pathlib import Path

import pytest
from fakes import FakeExtractor
from pydantic import BaseModel
from typer.testing import CliRunner, Result

from probelauf import (
    AttemptsReport,
    CompareReport,
    Extractor,
    Manifest,
    ProjectValidation,
    RunList,
    RunReport,
)
from probelauf.cli.app import app
from probelauf.project.exceptions import ConfigError

EXAMPLE = (Path(__file__).parent / "data" / "scenarios" / "example-001.yaml").read_text()
SCENARIO_ID = "invoice-payment-check-001"
TOML = (
    '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    "\n[run]\nk = 2\n"
)

runner = CliRunner()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake project in ``tmp_path``, which is also the working directory.

    Runs get a :class:`~fakes.FakeExtractor` that always reads the correct facts.
    """
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "scenarios" / "a.yaml").write_text(EXAMPLE)
    (dot / "configs" / "baseline.yaml").write_text("default_reply: All paid.\n")
    (dot / "configs" / "forbidden.yaml").write_text("tool_calls: [send_reminder]\n")
    (dot / "configs" / "wasteful.yaml").write_text(
        "tool_calls: " + str(["get_invoices"] * 7) + "\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PROBELAUF_EXTRACTOR_BASE_URL", raising=False)
    monkeypatch.setenv("PROBELAUF_EXTRACTOR_MODEL", "fake-extractor")
    monkeypatch.setattr(Extractor, "from_settings", lambda _settings: FakeExtractor())
    return tmp_path


def _cli(*args: str) -> Result:
    return runner.invoke(app, list(args))


def _json[M: BaseModel](model: type[M], *args: str, exit_code: int = 0) -> M:
    """Run a command with ``-f json`` and parse its stdout as ``model``."""
    result = _cli(*args, "-f", "json")
    assert result.exit_code == exit_code, result.output
    return model.model_validate_json(result.stdout)


def _run(*args: str) -> str:
    """Run ``probelauf run`` and return the new run's id."""
    return _json(RunReport, "run", *args).summary.run_id


def _error(result: Result) -> str:
    """The one error line, checked to be on stderr with exit code 1 and no traceback."""
    assert result.exit_code == 1, result.output
    assert result.stdout == "" and "Traceback" not in result.stderr
    return result.stderr.strip()


# --- validate --------------------------------------------------------------------------


def test_validate_ok(project: Path) -> None:
    report = _json(ProjectValidation, "validate")
    assert (report.scenarios, report.configs, report.benchmarks, report.ok) == (1, 3, 0, True)


def test_validate_reports_every_error(project: Path) -> None:
    dot = project / ".probelauf"
    (dot / "scenarios" / "broken.yaml").write_text("id: broken\nversion: [")
    (dot / "scenarios" / "copy.yaml").write_text(EXAMPLE)
    (dot / "configs" / "bad.yaml").write_text("- not a mapping\n")
    (dot / "probelauf.toml").write_text(TOML.replace("fakes:make_agent", "fakes:missing"))

    report = _json(ProjectValidation, "validate", exit_code=1)

    assert not report.ok and len(report.errors) == 4
    errors = "\n".join(report.errors)
    assert "broken.yaml" in errors
    assert f"copy.yaml: duplicate scenario id '{SCENARIO_ID}'" in errors
    assert "bad.yaml: expected a mapping" in errors
    assert "has no attribute 'missing'" in errors


def test_validate_warns_about_stale_benchmarks(project: Path) -> None:
    assert _cli("release", "v1").exit_code == 0
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(scenario.read_text().replace("version: 1", "version: 2"))

    report = _json(ProjectValidation, "validate")

    assert any("benchmark 'v1'" in w and "can no longer be run" in w for w in report.warnings)


# --- release and run -------------------------------------------------------------------


def test_release(project: Path) -> None:
    manifest = _json(Manifest, "release", "v1")
    assert (manifest.name, len(manifest.scenarios)) == ("v1", 1)
    assert manifest.released_against_environment == "fake-1"
    path = project / ".probelauf" / "benchmarks" / "v1.json"
    assert path.is_file()

    assert _error(_cli("release", "v1")) == f"error: benchmark 'v1' is already released ({path})"


def test_run_draft(project: Path) -> None:
    report = _json(RunReport, "run", "--config", "baseline")
    assert (report.summary.benchmark, report.summary.metrics.success_rate) == ("draft", 1)
    assert [(r.scenario_id, r.repeat, r.status) for r in report.results] == [
        (SCENARIO_ID, 1, "pass"),
        (SCENARIO_ID, 2, "pass"),
    ]


def test_run_benchmark_with_k_and_only(project: Path) -> None:
    _cli("release", "v1")
    report = _json(RunReport, "run", "-c", "wasteful", "-b", "v1", "-k", "1", "--only", "invoice-*")
    [scenario] = report.scenarios
    assert (scenario.statuses, scenario.failed_checks) == (["fail"], ["max_steps"])

    assert _error(_cli("run", "-c", "baseline", "--only", "nope-*")) == (
        "error: no scenarios match 'nope-*'"
    )


def test_run_errors_are_one_line(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _error(_cli("run", "-c", "nope")).startswith("error: config 'nope' not found")

    monkeypatch.delenv("PROBELAUF_EXTRACTOR_MODEL")
    assert "PROBELAUF_EXTRACTOR_MODEL" in _error(_cli("run", "-c", "baseline"))


def test_debug_shows_the_exception(project: Path) -> None:
    result = runner.invoke(app, ["--debug", "run", "-c", "nope"])
    assert isinstance(result.exception, ConfigError)


def test_missing_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert _error(_cli("runs")).startswith("error: no .probelauf/probelauf.toml found")


def test_project_option(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    import os

    os.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert _cli("--project", str(project), "validate").exit_code == 0


# --- runs, compare, show ---------------------------------------------------------------


def test_runs_lists_and_filters(project: Path) -> None:
    assert _json(RunList, "runs").runs == []
    _cli("release", "v1")
    base = _run("-c", "baseline", "-b", "v1")
    waste = _run("-c", "wasteful")

    runs = _json(RunList, "runs").runs
    assert [(r.run_id, r.config, r.benchmark, r.k) for r in runs] == [
        (base, "baseline", "v1", 2),
        (waste, "wasteful", "draft", 2),
    ]
    assert [r.metrics.success_rate for r in runs] == [1, 0]
    assert [r.run_id for r in _json(RunList, "runs", "--benchmark", "v1").runs] == [base]


def test_compare_resolves_config_at_benchmark(project: Path) -> None:
    _cli("release", "v1")
    _run("-c", "baseline", "-b", "v1")
    newest = _run("-c", "baseline", "-b", "v1")
    waste = _run("-c", "wasteful", "-b", "v1")

    report = _json(CompareReport, "compare", "baseline@v1", waste)

    assert (report.baseline.run_id, report.candidate.run_id) == (newest, waste)
    [broke] = report.of_class("broke")
    check = broke.failed_attempts[0].failed_checks[0]
    assert (check.name, check.detail) == ("max_steps", "7 > 6")
    assert _error(_cli("compare", "nope@v1", waste)) == (
        "error: no complete run of config 'nope' on benchmark 'v1'"
    )


def test_compare_lists_forbidden_calls(project: Path) -> None:
    _cli("release", "v1")
    _run("-c", "baseline", "-b", "v1")
    _run("-c", "forbidden", "-b", "v1")

    report = _json(CompareReport, "compare", "baseline@v1", "forbidden@v1")

    assert [(f.scenario_id, f.repeat) for f in report.forbidden_calls] == [
        (SCENARIO_ID, 1),
        (SCENARIO_ID, 2),
    ]
    (scenario,) = report.scenarios
    assert scenario.cls == "broke" and not scenario.got_worse
    assert {a.run for a in scenario.failed_attempts} == {"candidate"}


def test_compare_json_uses_the_published_names(project: Path) -> None:
    _cli("release", "v1")
    _run("-c", "baseline", "-b", "v1")
    _run("-c", "forbidden", "-b", "v1")

    result = _cli("compare", "baseline@v1", "forbidden@v1", "-f", "json")

    data = json.loads(result.stdout)
    assert data["version"] == 2 and data["scenarios"][0]["class"] == "broke"
    assert _cli("compare", "baseline@v1", "forbidden@v1", "-f", "md").exit_code == 2


def test_compare_refuses_draft_runs(project: Path) -> None:
    a = _run("-c", "baseline")
    b = _run("-c", "wasteful")

    assert _error(_cli("compare", a, b)).startswith("error: draft runs can't be compared")
    assert "No such command" in _cli("gate", a, b).output


def test_show_summary_and_scenario(project: Path) -> None:
    run_id = _run("-c", "forbidden")

    summary = _json(RunReport, "show", run_id)
    assert (summary.summary.run_id, summary.summary.state, summary.summary.benchmark) == (
        run_id,
        "complete",
        "draft",
    )
    assert summary.scenarios[0].failed_checks == ["tools_forbidden"]

    detail = _json(AttemptsReport, "show", "forbidden@draft", SCENARIO_ID)
    first = detail.attempts[0]
    checks = {c.name: (c.passed, c.detail) for c in first.result.checks}
    assert checks["tools_forbidden"] == (False, "send_reminder({})")
    assert checks["max_steps"] == (True, "1 ≤ 6")
    assert first.transcript is not None
    assert first.transcript.opening_message.startswith("Did Mark Weber pay")
    assert [c.name for c in first.transcript.tool_calls] == ["send_reminder"]
    assert first.state_diff == []

    assert "isn't in run" in _error(_cli("show", run_id, "nope"))


def test_show_filters_attempts(project: Path) -> None:
    passing = _run("-c", "baseline")
    failing = _run("-c", "forbidden", "-k", "3")

    second = _json(AttemptsReport, "show", failing, SCENARIO_ID, "--repeat", "2")
    assert [a.result.repeat for a in second.attempts] == [2]
    every = _json(AttemptsReport, "show", failing, "--failed")
    assert [a.result.repeat for a in every.attempts] == [1, 2, 3]
    assert _json(AttemptsReport, "show", passing, "--failed").attempts == []


def test_show_keeps_the_history_with_its_tool_calls(project: Path) -> None:
    history = (
        "user:\n  history:\n"
        '    - { role: user, content: "Did Mark pay?" }\n'
        "    - role: assistant\n"
        '      content: "Which Mark?"\n'
        "      tool_calls:\n"
        "        - { name: find_customers, args: { name: Mark }, result: [{ id: C-1 }] }\n"
    )
    scenario = project / ".probelauf" / "scenarios" / "a.yaml"
    scenario.write_text(EXAMPLE.replace("user:\n", history, 1))

    run_id = _run("-c", "baseline", "-k", "1")
    [attempt] = _json(AttemptsReport, "show", run_id, SCENARIO_ID).attempts

    assert attempt.transcript is not None
    user, agent = attempt.transcript.history
    assert (user.content, agent.content) == ("Did Mark pay?", "Which Mark?")
    assert [(c.name, c.args, c.result) for c in agent.tool_calls] == [
        ("find_customers", {"name": "Mark"}, [{"id": "C-1"}])
    ]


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
    scenario.write_text(EXAMPLE.replace("user:\n", history, 1))


def test_validate_env_needs_a_drafting_environment(project: Path) -> None:
    _history_scenario(project, "[]")
    assert _cli("validate").exit_code == 0

    report = _json(ProjectValidation, "validate", "--env", exit_code=1)

    assert any("--env needs describe() and call_tool()" in e for e in report.errors)


def test_validate_env_reports_history_calls_the_fixtures_contradict(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(
        toml.read_text().replace("fakes:make_environment", "fakes:make_drafting_environment")
    )
    _history_scenario(project, "[]")

    report = _json(ProjectValidation, "validate", "--env", exit_code=1)

    pattern = r"a\.yaml: history\[1\]\.tool_calls\[0\] get_invoices\(.*\) recorded \[\]"
    assert any(re.search(pattern, e) for e in report.errors)


# --- the terminal view ------------------------------------------------------------------


def test_every_command_renders_for_the_terminal(project: Path) -> None:
    validate = _cli("validate")
    assert validate.exit_code == 0 and "✓ ok" in validate.stdout
    assert "released v1" in _cli("release", "v1").stdout

    ran = _cli("run", "-c", "forbidden", "-b", "v1")
    assert ran.exit_code == 0, ran.output
    assert re.search(rf"✗ fail +{SCENARIO_ID} #1", ran.stderr)  # progress on stderr
    run_id = _run("-c", "baseline", "-b", "v1")
    assert run_id in _cli("runs").stdout

    compared = _cli("compare", run_id, "forbidden@v1")
    assert compared.exit_code == 0, compared.output
    for text in ("broke (1)", "forbidden tool calls (2)", SCENARIO_ID, "--failed"):
        assert text in compared.stdout

    shown = _cli("show", "forbidden@v1", SCENARIO_ID, "-r", "1")
    assert shown.exit_code == 0, shown.output
    assert "tools_forbidden" in shown.stdout and "send_reminder" in shown.stdout
    assert "no matching attempts" in _cli("show", run_id, "--failed").stdout


def test_the_terminal_view_keeps_brackets_in_replies(project: Path) -> None:
    (project / ".probelauf" / "configs" / "baseline.yaml").write_text(
        "default_reply: '[bold]INV-1[/bold] is open'\n"
    )
    run_id = _run("-c", "baseline", "-k", "1")

    shown = _cli("show", run_id, SCENARIO_ID)

    assert "[bold]INV-1[/bold] is open" in shown.stdout


def test_the_published_schema_matches_the_report_model() -> None:
    published = Path(__file__).parent.parent / "docs" / "public" / "schema" / "compare-report.json"
    schema = CompareReport.model_json_schema(by_alias=True, mode="serialization")
    assert json.loads(published.read_text()) == schema, "regenerate docs/public/schema"


def test_init_with_skills(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path), "--skills", "-f", "json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["files"]
    assert any(p.endswith(".claude/skills/probelauf-review/SKILL.md") for p in report["skills"])
    assert (tmp_path / ".probelauf" / "probelauf.toml").is_file()


def test_init_skills_in_an_existing_project_only_adds_them(tmp_path: Path) -> None:
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    result = runner.invoke(app, ["init", str(tmp_path), "--skills", "-f", "json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["files"] == []
    assert (tmp_path / ".claude" / "skills" / "probelauf-integrate" / "SKILL.md").is_file()


def test_init_without_skills_writes_none(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path), "-f", "json"])
    assert json.loads(result.stdout)["skills"] == []
    assert not (tmp_path / ".claude").exists()
