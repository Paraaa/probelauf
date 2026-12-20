"""Constants of the project stage: folder layout, defaults and names."""

import re

PROJECT_DIR = ".probelauf"
"""Folder that holds everything Probelauf owns in a project."""

PROJECT_FILE = "probelauf.toml"
"""Project file inside :data:`PROJECT_DIR`."""

ENV_FILE = ".env"
"""File with model endpoint settings, searched from the project folder upwards."""

DEFAULT_MAX_STEPS = 10
"""Step budget for scenarios that don't set ``max_steps``, unless ``probelauf.toml`` changes it."""

DEFAULT_TEST_SHARE = 0.3
"""Expected share of scenarios in the test set, unless ``[optimize] test_share`` changes it."""

DEFAULT_ROUNDS = 5
"""Candidates an optimization tries, unless ``[optimize] rounds`` or ``--rounds`` change it."""

OPTIMIZATIONS_DIR = "optimizations"
"""Folder inside :data:`PROJECT_DIR` with one folder per optimization."""

DRAFT = "draft"
"""Benchmark name of a run over the current scenarios instead of a release."""

NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
"""Allowed names of agent configs, benchmarks and runs; use it with ``fullmatch``."""

TEMPLATE_FILES = {
    "probelauf.toml": "probelauf.toml",
    "probelauf_adapters.py": "probelauf_adapters.py",
    ".gitignore": "gitignore",
    "configs/baseline.yaml": "baseline.yaml",
    "scenarios/example-read-only-001.yaml": "example-read-only-001.yaml",
    "traces/example-001.json": "example-trace.json",
}
"""Path inside ``.probelauf/`` to its template in ``probelauf/project/templates/``."""

SKILLS_DIR = ".claude/skills"
"""Folder, relative to the project root, where ``probelauf init --skills`` puts the skills.

Claude Code finds project skills there.
"""

EXAMPLE_RENAMES = {"env.example": ".env.example"}
"""File names in the packaged examples that are written under another name."""

EXAMPLE_REQUIREMENTS = ("mcp",)
"""Modules the examples import beyond the core, installed by the ``examples`` extra."""
