from pathlib import Path

import pytest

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
