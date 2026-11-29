"""Where the example's files are: in the repository, or in a copy from ``probelauf init``.

In the repository the package sits in ``examples/invoicing/src/``; in a copy made by
``probelauf init --example invoicing`` it sits directly in the project folder. Both have a
``traces/`` folder next to them, which is how the example finds its root.
"""

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
"""The ``invoicing_example`` package folder."""


def example_dir() -> Path:
    """Return the example's root: the nearest folder above the package with ``traces/``.

    Returns:
        Path: ``examples/invoicing/`` in the repository, the project folder in a copy, or
        the package's parent folder if neither has ``traces/``.
    """
    return next((d for d in PACKAGE_DIR.parents if (d / "traces").is_dir()), PACKAGE_DIR.parent)
