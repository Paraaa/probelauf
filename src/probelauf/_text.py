"""Rendering values in messages, reports and prompts."""

import json
from typing import Any


def to_json(value: Any, *, sort_keys: bool = False) -> str:
    """Render a value as one line of JSON; values JSON can't encode become strings.

    Args:
        value (Any): The value.
        sort_keys (bool): Sort mapping keys, for output that must be stable.

    Returns:
        str: The JSON text, non-ASCII characters kept.
    """
    return json.dumps(value, ensure_ascii=False, sort_keys=sort_keys, default=str)


def shorten(text: str, limit: int) -> str:
    """Cut ``text`` to at most ``limit`` characters, ending with ``…`` if it was cut.

    Args:
        text (str): The text.
        limit (int): Maximum length, at least 1.

    Returns:
        str: ``text`` itself, or its first ``limit - 1`` characters and ``…``.
    """
    return text if len(text) <= limit else text[: limit - 1] + "…"


def number(value: float | None, fmt: str) -> str:
    """Format a number, or ``–`` for a missing one.

    Args:
        value (float | None): The number.
        fmt (str): Format spec, e.g. ``".1f"``.

    Returns:
        str: The formatted number.
    """
    return "–" if value is None else format(value, fmt)


def change(a: float | None, b: float | None) -> str:
    """Render the relative change from ``a`` to ``b`` after two spaces, e.g. ``"  +40%"``.

    Args:
        a (float | None): The old value.
        b (float | None): The new value.

    Returns:
        str: The change, or an empty string if either is missing or ``a`` is zero.
    """
    if a is None or b is None or a == 0:
        return ""
    return f"  {(b - a) / a:+.0%}"
