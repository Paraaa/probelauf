from pathlib import Path

import pytest
from fakes import FakeDraftingEnvironment, FakeEnvironment

from probelauf import Project, load_project, release, validate_project

EXAMPLE = (Path(__file__).parent / "data" / "scenarios" / "example-001.yaml").read_text()
TOML = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """A fake project with one scenario and one config."""
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    (dot / "scenarios" / "a.yaml").write_text(EXAMPLE)
    (dot / "configs" / "baseline.yaml").write_text("default_reply: All paid.\n")
    return load_project(tmp_path)


def test_a_clean_project_is_ok(project: Project) -> None:
    report = validate_project(project)
    assert report.ok
    assert (report.scenarios, report.configs, report.benchmarks) == (1, 1, 0)
    assert report.errors == [] and report.warnings == []


def test_every_error_is_collected(project: Project) -> None:
    (project.scenarios_dir / "broken.yaml").write_text("id: broken\nversion: [")
    (project.scenarios_dir / "copy.yaml").write_text(EXAMPLE)
    (project.configs_dir / "bad.yaml").write_text("- not a mapping\n")

    report = validate_project(project)

    assert not report.ok
    assert len(report.errors) == 3
    assert any("broken.yaml" in e for e in report.errors)
    assert any("copy.yaml: duplicate scenario id" in e for e in report.errors)
    assert any("bad.yaml: expected a mapping" in e for e in report.errors)


def test_a_policy_config_that_does_not_exist_is_an_error(project: Project) -> None:
    toml = project.root / "probelauf.toml"
    toml.write_text(TOML + '\n[draft]\npolicy_config = "missing"\n')

    report = validate_project(load_project(project.root))

    assert report.errors == [
        f".probelauf/probelauf.toml: [draft] policy_config 'missing' is not a config in "
        f"{project.configs_dir}"
    ]


def test_a_stale_benchmark_is_a_warning(project: Project) -> None:
    release(project, "v1", "env-1")
    scenario = project.scenarios_dir / "a.yaml"
    scenario.write_text(scenario.read_text().replace("version: 1", "version: 2"))

    report = validate_project(project)

    assert report.ok and report.benchmarks == 1
    assert len(report.warnings) == 1 and "can no longer be run" in report.warnings[0]


def test_a_scenario_that_inaction_passes_is_a_warning(project: Project) -> None:
    weak = EXAMPLE.replace("  answer_facts:\n    unpaid: [INV-1043]\n    all_paid: false\n", "")
    (project.scenarios_dir / "a.yaml").write_text(weak)

    report = validate_project(project)

    assert report.ok
    assert report.warnings == [
        "a.yaml: an agent that does nothing passes; add answer_facts (e.g. declined: true), "
        "or an end_state the agent has to bring about"
    ]


def test_trace_files_in_traces_dir_are_checked(project: Project) -> None:
    toml = project.root / "probelauf.toml"
    toml.write_text(TOML + '[draft]\ntraces_dir = "traces"\n')
    report = validate_project(load_project(project.root))
    assert report.errors == [
        ".probelauf/probelauf.toml: [draft] traces_dir "
        f"{project.root / 'traces'} is not a directory"
    ]

    (project.root / "traces").mkdir()
    (project.root / "traces" / "t-1.json").write_text('{"id": "t-1"}')
    report = validate_project(load_project(project.root))
    assert len(report.errors) == 1 and "t-1.json" in report.errors[0]


HISTORY = """user:
  history:
    - { role: user, content: "Did Mark pay?" }
    - role: assistant
      content: "Two are open."
      tool_calls:
        - { name: get_invoices, args: { customer_id: C-1182 }, result: [] }
"""


def _use(monkeypatch: pytest.MonkeyPatch, env: FakeEnvironment) -> None:
    """Make the project's environment factory return ``env``."""
    monkeypatch.setattr("fakes.make_environment", lambda: env)


def _fail(message: str) -> None:
    raise RuntimeError(message)


def test_env_starts_and_describes_the_environment_without_history_calls(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = FakeDraftingEnvironment()
    described: list[bool] = []
    describe = env.describe
    monkeypatch.setattr(env, "describe", lambda: (described.append(True), describe())[1])
    _use(monkeypatch, env)

    report = validate_project(project, env=True)

    assert report.errors == [] and report.warnings == []
    assert env.calls == ["setup", "teardown"]
    assert described == [True]
    assert env.tool_calls == []


def test_without_env_the_environment_is_not_started(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = FakeDraftingEnvironment()
    _use(monkeypatch, env)
    assert validate_project(project).ok
    assert env.calls == []


@pytest.mark.parametrize("history", ["user:\n", HISTORY])
def test_env_reports_a_failing_describe_once(
    project: Project, monkeypatch: pytest.MonkeyPatch, history: str
) -> None:
    (project.scenarios_dir / "a.yaml").write_text(EXAMPLE.replace("user:\n", history, 1))
    env = FakeDraftingEnvironment()
    monkeypatch.setattr(env, "describe", lambda: _fail("no tools"))
    _use(monkeypatch, env)

    report = validate_project(project, env=True)

    assert report.errors == ["environment describe() failed: RuntimeError: no tools"]
    assert env.calls == ["setup", "teardown"]


def test_env_without_drafting_methods_is_a_warning(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = FakeEnvironment()
    _use(monkeypatch, env)

    report = validate_project(project, env=True)

    assert report.ok
    assert report.warnings == [
        "fakes:make_environment returned FakeEnvironment without describe() and call_tool() "
        "(DraftingEnvironment), so --env only checked that it starts"
    ]
    assert env.calls == ["setup", "teardown"]


def test_env_without_drafting_methods_is_an_error_with_history_calls(project: Project) -> None:
    (project.scenarios_dir / "a.yaml").write_text(EXAMPLE.replace("user:\n", HISTORY, 1))

    report = validate_project(project, env=True)

    assert report.warnings == []
    assert len(report.errors) == 1
    assert "can't check the tool calls in histories" in report.errors[0]


def test_env_reports_a_failing_setup_next_to_other_errors(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project.configs_dir / "bad.yaml").write_text("- not a mapping\n")
    env = FakeDraftingEnvironment()
    monkeypatch.setattr(env, "setup", lambda: _fail("port taken"))
    _use(monkeypatch, env)

    report = validate_project(project, env=True)

    assert len(report.errors) == 2
    assert "bad.yaml" in report.errors[0]
    assert "environment setup failed" in report.errors[1] and "port taken" in report.errors[1]


def test_env_lists_a_broken_factory_once(project: Project) -> None:
    toml = project.root / "probelauf.toml"
    toml.write_text(TOML.replace("make_environment", "missing"))

    report = validate_project(load_project(project.root), env=True)

    assert len(report.errors) == 1 and "missing" in report.errors[0]
