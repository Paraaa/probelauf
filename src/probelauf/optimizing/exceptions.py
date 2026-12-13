"""Errors of the optimizing stage."""

from probelauf.exceptions import ProbelaufError


class OptimizeError(ProbelaufError):
    """An optimization can't start: the config, benchmark or scenario sets don't allow it."""


class ProposalError(ProbelaufError):
    """An optimizer proposed prompts that can't be used. The round is skipped."""
