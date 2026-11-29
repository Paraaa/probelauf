"""Errors of the core: scenario files."""

from probelauf.exceptions import ProbelaufError


class ScenarioError(ProbelaufError):
    """A scenario file could not be loaded or is invalid."""
