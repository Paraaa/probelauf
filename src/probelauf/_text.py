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
