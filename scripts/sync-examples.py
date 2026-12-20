"""Copy each example's system code and the skills into the package, for ``probelauf init``.

The example copy holds what a reader gets before they start the tutorial
(``init --example``): the system under test and its recorded conversations, but not the
Probelauf adapter and not ``.probelauf/``. The skills copy is what ``init --skills`` writes
to ``.claude/skills/``. ``examples/`` and ``skills/`` stay the source; never edit the copies
by hand.

Usage: ``python scripts/sync-examples.py [--check]``. With ``--check`` nothing is written,
and the exit code is 1 if the copy differs from ``examples/``.
"""

import argparse
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
"""The repository root."""

TARGET = REPO / "src" / "probelauf" / "project" / "examples"
"""Where the example copies live inside the package."""

SKILLS_TARGET = REPO / "src" / "probelauf" / "project" / "skills"
"""Where the skill copies live inside the package."""

EXAMPLES = {
    "invoicing": {
        "examples/invoicing/src/invoicing_example/*.py": "invoicing_example",
        "examples/invoicing/traces/chatlogs/*.json": "traces/chatlogs",
        ".env.example": ".",
    },
    "ticketing": {
        "examples/ticketing/src/ticketing_example/*.py": "ticketing_example",
        "examples/ticketing/traces/*.json": "traces",
        ".env.example": ".",
    },
}
"""Example name to source glob (relative to the repository) to folder inside the copy."""

EXCLUDE = {"probelauf_adapter.py"}
"""File names left out: the reader writes them."""

RENAME = {".env.example": "env.example"}
"""Source name to name in the package; ``probelauf init`` renames them back."""


def expected_files() -> dict[Path, bytes]:
    """Return every file the copies should contain, by absolute path.

    Returns:
        dict[Path, bytes]: Path to content.
    """
    files: dict[Path, bytes] = {}
    for source in sorted((REPO / "skills").rglob("*")):
        if source.is_file():
            files[SKILLS_TARGET / source.relative_to(REPO / "skills")] = source.read_bytes()
    for name, sources in EXAMPLES.items():
        for pattern, folder in sources.items():
            for source in sorted(REPO.glob(pattern)):
                if source.name in EXCLUDE:
                    continue
                dest = TARGET / name / folder / RENAME.get(source.name, source.name)
                files[dest] = source.read_bytes()
    return files


def actual_files() -> dict[Path, bytes]:
    """Return every file currently in :data:`TARGET` and :data:`SKILLS_TARGET`, without caches.

    Returns:
        dict[Path, bytes]: Path to content.
    """
    return {
        p: p.read_bytes()
        for target in (TARGET, SKILLS_TARGET)
        for p in sorted(target.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def differences() -> list[str]:
    """Return one line per file that is missing, extra or different in the copy.

    Returns:
        list[str]: Empty if the copy is up to date.
    """
    want, have = expected_files(), actual_files()
    return [
        f"{'missing' if p not in have else 'extra' if p not in want else 'differs'}: "
        f"{p.relative_to(REPO)}"
        for p in sorted(want.keys() | have.keys())
        if want.get(p) != have.get(p)
    ]


def sync() -> None:
    """Replace the copies with fresh ones from ``examples/``."""
    shutil.rmtree(TARGET, ignore_errors=True)
    shutil.rmtree(SKILLS_TARGET, ignore_errors=True)
    for path, content in expected_files().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def main() -> None:
    """Sync the copies, or with ``--check`` report whether they are up to date."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only report differences")
    args = parser.parse_args()
    if not args.check:
        sync()
        print(f"synced {len(expected_files())} file(s) into {TARGET.parent.relative_to(REPO)}")
        return
    diff = differences()
    for line in diff:
        print(line)
    if diff:
        print("run: python scripts/sync-examples.py", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
