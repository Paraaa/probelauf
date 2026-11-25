"""Create a new project: ``.probelauf/`` with a config, a scenario and adapter templates."""

from importlib.resources import files
from pathlib import Path

from probelauf.project.config import PROJECT_DIR, ConfigError, Project, load_project

_FILES = {
    "probelauf.toml": "probelauf.toml",
    "probelauf_adapters.py": "probelauf_adapters.py",
    ".gitignore": "gitignore",
    "configs/baseline.yaml": "baseline.yaml",
    "scenarios/example-read-only-001.yaml": "example-read-only-001.yaml",
}
"""Path inside ``.probelauf/`` to its template in ``probelauf/project/templates/``."""


def init_project(path: str | Path = ".") -> Project:
    """Create ``.probelauf/`` in a directory, ready to run.

    Writes ``probelauf.toml``, ``probelauf_adapters.py`` with an in-memory environment and a
    fixed-reply agent to replace, ``configs/baseline.yaml``, one example scenario, and a
    ``.gitignore`` for ``runs/``. ``probelauf validate`` and ``probelauf run -c baseline``
    work right away.

    Args:
        path (str | Path): The root of the system under test. Created if it doesn't exist.

    Returns:
        Project: The new project.

    Raises:
        ConfigError: ``path`` already has a ``.probelauf/`` folder, or is a file.
    """
    root = Path(path).resolve()
    target = root / PROJECT_DIR
    if target.exists():
        raise ConfigError(f"{target} already exists; not overwriting it")
    if root.exists() and not root.is_dir():
        raise ConfigError(f"{root} is not a directory")
    templates = files("probelauf.project") / "templates"
    for dest, source in _FILES.items():
        out = target / dest
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text((templates / source).read_text(encoding="utf-8"), encoding="utf-8")
    return load_project(target)
