"""The base of every Probelauf error, and the errors of the top-level modules."""


class ProbelaufError(Exception):
    """Base class of every error Probelauf raises.

    Catch it to handle any Probelauf error at once. Each subpackage defines its own subclasses
    in its ``exceptions`` module.
    """


class LlmError(ProbelaufError):
    """The model server can't be reached, rejects the request, or isn't configured."""
