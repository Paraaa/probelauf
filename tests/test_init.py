import subprocess
import sys
from pathlib import Path

import pytest
from fakes import FakeDraftModel, FakeExtractor

from probelauf import (
    ConfigError,
    draft_traces,
    example_names,
    init_example,
    init_project,
    init_skills,
    load_project,
    load_run,
    run,
    skill_names,
    validate_project,
)


def test_a_new_project_validates_and_runs(tmp_path: Path) -> None:
    project = init_project(tmp_path / "system")

    assert project.root == (tmp_path / "system" / ".probelauf").resolve()
    assert (project.root / ".gitignore").read_text().splitlines()[0] == "runs/"
    assert validate_project(project).ok

    run_id = run(project, "baseline")

    results = load_run(project, run_id).results
    assert len(results) == project.k == 3
    assert {r.status for r in results} == {"pass"}


def test_a_new_project_drafts_from_its_example_trace(tmp_path: Path) -> None:
    project = init_project(tmp_path)
    proposal = {
        "reasoning": "The agent tried to cancel the shipped order; only A-1 is open.",
        "slug": "open-orders",
        "goal": "Know which order can be cancelled",
        "archetype": "read_only",
        "reference_calls": [{"name": "list_orders", "args": {"customer": "C-1"}}],
        "answer_facts": {"open": ["A-1"]},
        "extra_fixtures": {},
    }

    summary = draft_traces(
        project,
        FakeDraftModel([proposal]),
        extractor=FakeExtractor({"open": ["A-1"]}),
    )

    assert summary.traces_read == 1
    assert summary.drafted == {"open-orders-001": "pass"}


def test_init_refuses_to_overwrite(tmp_path: Path) -> None:
    init_project(tmp_path)
    toml = tmp_path / ".probelauf" / "probelauf.toml"
    toml.write_text(toml.read_text() + "# edited\n")

    with pytest.raises(ConfigError, match="already exists"):
        init_project(tmp_path)
    assert toml.read_text().endswith("# edited\n")
    assert load_project(tmp_path).k == 3


def test_init_needs_a_directory(tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.write_text("")
    with pytest.raises(ConfigError, match="is not a directory"):
        init_project(file)


# --- init --example -------------------------------------------------------------------


def test_example_names_lists_the_bundled_examples() -> None:
    assert example_names() == ["invoicing", "ticketing"]


def test_init_example_ticketing_has_the_system_and_its_traces(tmp_path: Path) -> None:
    names = {p.relative_to(tmp_path).as_posix() for p in init_example("ticketing", tmp_path)}
    assert {"ticketing_example/server.py", "traces/tr-001.json", ".env.example"} <= names
    assert not (tmp_path / ".probelauf" / "probelauf_adapters.py").exists()


def test_init_example_copies_the_system_without_adapter_or_project(tmp_path: Path) -> None:
    written = init_example("invoicing", tmp_path)

    names = {p.relative_to(tmp_path).as_posix() for p in written}
    assert {"invoicing_example/server.py", "traces/chatlogs/c-001.json", ".env.example"} <= names
    assert ".probelauf/.gitignore" in names
    assert not (tmp_path / "invoicing_example" / "probelauf_adapter.py").exists()
    assert not (tmp_path / ".probelauf" / "probelauf.toml").exists()
    assert not any("__pycache__" in n for n in names)


def test_init_example_refuses_to_overwrite(tmp_path: Path) -> None:
    init_example("invoicing", tmp_path)
    with pytest.raises(ConfigError, match="already exists"):
        init_example("invoicing", tmp_path)


def test_init_example_rejects_an_unknown_name(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="unknown example 'nope'; known: invoicing"):
        init_example("nope", tmp_path)
    assert not tmp_path.joinpath(".probelauf").exists()


def test_init_example_needs_the_examples_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    with pytest.raises(ConfigError, match=r"pip install 'probelauf\[examples\]'"):
        init_example("invoicing", tmp_path)


def test_the_packaged_examples_match_examples() -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "sync-examples.py"
    result = subprocess.run(
        [sys.executable, str(script), "--check"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_bundled_skills_are_the_repository_skills() -> None:
    repo_skills = Path(__file__).resolve().parents[1] / "skills"
    assert skill_names() == sorted(p.name for p in repo_skills.iterdir() if p.is_dir())
    assert {"probelauf-integrate", "probelauf-review"} <= set(skill_names())


def test_init_skills_writes_and_updates_them(tmp_path: Path) -> None:
    other = tmp_path / ".claude" / "skills" / "mine" / "SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_text("mine")

    written = init_skills(tmp_path)

    review = tmp_path / ".claude" / "skills" / "probelauf-review" / "SKILL.md"
    assert review in written
    assert review.read_text().startswith("---\nname: probelauf-review\n")
    review.write_text("outdated")
    assert init_skills(tmp_path) == written
    assert review.read_text().startswith("---\nname: probelauf-review\n")
    assert other.read_text() == "mine"


def test_init_skills_refuses_a_file(tmp_path: Path) -> None:
    (tmp_path / "f").write_text("")
    with pytest.raises(ConfigError, match="is not a directory"):
        init_skills(tmp_path / "f")
