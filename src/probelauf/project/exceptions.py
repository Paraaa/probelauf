"""Errors of the project stage: configuration and storage."""

from probelauf.exceptions import ProbelaufError


class ConfigError(ProbelaufError):
    """The project, a factory or an agent config is missing or invalid."""


class StoreError(ProbelaufError):
    """A benchmark or run is missing, invalid or would be overwritten."""
