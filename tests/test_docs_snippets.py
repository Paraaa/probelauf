"""The code snippets the documentation imports exist.

VitePress includes the whole file when a ``#region`` isn't found, so a renamed or removed
region wouldn't break the build. This test does.
"""

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"

SNIPPET = re.compile(r"^<<< @/(?P<path>[^#{\s]+)(?:#(?P<region>[\w*-]+))?", re.M)
"""A VitePress snippet import with an ``@/`` path and an optional region."""


def _pages() -> list[Path]:
    return [p for p in DOCS.rglob("*.md") if "node_modules" not in p.parts]


def _has_region(text: str, name: str) -> bool:
    """Both markers in a form VitePress recognises for ``#`` comments."""
    lines = [line.strip() for line in text.splitlines()]
    return any(re.fullmatch(rf"# ?region {re.escape(name)}", line) for line in lines) and any(
        re.fullmatch(rf"# ?endregion {re.escape(name)}", line) for line in lines
    )


def test_every_snippet_file_and_region_exists() -> None:
    imports = [(page, m) for page in _pages() for m in SNIPPET.finditer(page.read_text())]
    assert imports, "no snippet imports found"
    for page, m in imports:
        target = (DOCS / m["path"]).resolve()
        where = f"{page.relative_to(DOCS)}: {m[0]}"
        assert target.is_file(), f"{where}: file not found"
        if m["region"]:
            assert _has_region(target.read_text(), m["region"]), f"{where}: region not found"
