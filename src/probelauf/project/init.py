"""Create a new project: ``.probelauf/`` with templates, or a copy of a bundled example.

Both can come with the bundled Claude Code skills in ``.claude/skills/``.
"""

import importlib.util
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

from probelauf.project.config import Project, load_project
from probelauf.project.constants import (
    EXAMPLE_RENAMES,
    EXAMPLE_REQUIREMENTS,
    PROJECT_DIR,
    SKILLS_DIR,
    TEMPLATE_FILES,
)
from probelauf.project.exceptions import ConfigError


def init_project(path: str | Path = ".") -> Project:
    """Create ``.probelauf/`` in a directory, ready to run.

    Writes ``probelauf.toml``, ``probelauf_adapters.py`` with an in-memory environment and a
    fixed-reply agent to replace, ``configs/baseline.yaml``, one example scenario, one example
    trace in ``traces/``, and a ``.gitignore`` for ``runs/``. ``probelauf validate`` and
    ``probelauf run -c baseline`` work right away, ``probelauf draft`` once a drafter model
    is configured.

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
    for dest, source in TEMPLATE_FILES.items():
        out = target / dest
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text((templates / source).read_text(encoding="utf-8"), encoding="utf-8")
    return load_project(target)


def example_names() -> list[str]:
    """Return the names of the examples bundled with the package.

    Returns:
        list[str]: Sorted names, e.g. ``["invoicing"]``.
    """
    root = files("probelauf.project") / "examples"
    return sorted(e.name for e in root.iterdir() if e.is_dir() and not e.name.startswith("_"))


def init_example(name: str, path: str | Path = ".") -> list[Path]:
    """Copy a bundled example system into a directory, next to an empty ``.probelauf/``.

    The copy holds the system under test and its recorded conversations, without the
    Probelauf adapter or any project files: that's what the tutorial builds. ``.probelauf/``
    only gets a ``.gitignore`` for ``runs/``.

    Args:
        name (str): One of :func:`example_names`.
        path (str | Path): Where to copy it. Created if it doesn't exist.

    Returns:
        list[Path]: Every file written, sorted.

    Raises:
        ConfigError: The name is unknown, the ``examples`` extra isn't installed, ``path``
            is a file, or a file to write or ``.probelauf/`` already exists. Raised before
            anything is written.
    """
    if name not in example_names():
        raise ConfigError(f"unknown example {name!r}; known: {', '.join(example_names())}")
    missing = [m for m in EXAMPLE_REQUIREMENTS if importlib.util.find_spec(m) is None]
    if missing:
        raise ConfigError(
            f"the example needs {', '.join(missing)}; install it with "
            "pip install 'probelauf[examples]'"
        )
    root = Path(path).resolve()
    if root.exists() and not root.is_dir():
        raise ConfigError(f"{root} is not a directory")
    writes = dict(_example_files(files("probelauf.project") / "examples" / name, root))
    writes[root / PROJECT_DIR / ".gitignore"] = (
        files("probelauf.project") / "templates" / TEMPLATE_FILES[".gitignore"]
    ).read_bytes()
    existing = [p for p in [root / PROJECT_DIR, *writes] if p.exists()]
    if existing:
        raise ConfigError(f"{existing[0]} already exists; not overwriting it")
    for dest, content in writes.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    return sorted(writes)


def skill_names() -> list[str]:
    """Return the names of the Claude Code skills bundled with the package.

    Returns:
        list[str]: Sorted names, e.g. ``["probelauf-integrate", "probelauf-review"]``.
    """
    root = files("probelauf.project") / "skills"
    return sorted(e.name for e in root.iterdir() if e.is_dir() and not e.name.startswith("_"))


def init_skills(path: str | Path = ".") -> list[Path]:
    """Copy the bundled Claude Code skills into ``.claude/skills/`` of a directory.

    The skills are versioned with the package, so this overwrites the files of the bundled
    skills to update them; other skills in ``.claude/skills/`` stay untouched.

    Args:
        path (str | Path): The project root. Created if it doesn't exist.

    Returns:
        list[Path]: Every file written, sorted.

    Raises:
        ConfigError: ``path`` is a file.
    """
    root = Path(path).resolve()
    if root.exists() and not root.is_dir():
        raise ConfigError(f"{root} is not a directory")
    source = files("probelauf.project") / "skills"
    writes = [
        item
        for name in skill_names()
        for item in _example_files(source / name, root / SKILLS_DIR / name)
    ]
    for dest, content in writes:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    return sorted(dest for dest, _ in writes)


def _example_files(source: Traversable, dest: Path) -> list[tuple[Path, bytes]]:
    """List the files below a packaged folder with their destination paths."""
    out: list[tuple[Path, bytes]] = []
    for entry in source.iterdir():
        if entry.name == "__pycache__":
            continue
        target = dest / EXAMPLE_RENAMES.get(entry.name, entry.name)
        if entry.is_dir():
            out.extend(_example_files(entry, target))
        else:
            out.append((target, entry.read_bytes()))
    return out
