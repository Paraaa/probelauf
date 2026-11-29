"""Errors of the comparing stage."""

from probelauf.exceptions import ProbelaufError


class CompareError(ProbelaufError):
    """Two runs can't be compared: a draft run, or different benchmarks."""
