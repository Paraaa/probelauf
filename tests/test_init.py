from pathlib import Path

import pytest

from probelauf import (
    ConfigError,
    init_project,
    load_project,
    load_run,
    run,
    validate_project,
)


def test_a_new_project_validates_and_runs(tmp_path: Path) -> None:
    project = init_project(tmp_path / "system")

    assert project.root == (tmp_path / "system" / ".probelauf").resolve()
    assert (project.root / ".gitignore").read_text().splitlines()[0] == "runs/"
    assert validate_project(project).ok

    run_id = run(project, "baseline", out=lambda _: None)

    results = load_run(project, run_id).results
    assert len(results) == project.k == 3
    assert {r.status for r in results} == {"pass"}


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
