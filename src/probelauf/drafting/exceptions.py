"""Errors of the drafting stage: traces, drafts and their review."""

from probelauf.exceptions import ProbelaufError


class TraceError(ProbelaufError):
    """A trace or trace source is invalid."""


class ScaffoldError(ProbelaufError):
    """The scaffold can't be built: the cut isn't a reply to a user, or the fixture hook failed."""


class GroundTruthError(ProbelaufError):
    """A draft's fixtures, reference calls and expectations don't fit together."""


class DraftError(ProbelaufError):
    """A proposal can't be turned into a valid scenario. The message goes back to the model."""


class ReviewError(ProbelaufError):
    """A draft is missing, invalid, or would overwrite an existing scenario."""
