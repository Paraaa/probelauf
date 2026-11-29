"""Comparing JSON values the way grading does."""

from typing import Any

from pydantic import JsonValue


def values_equal(a: Any, b: Any) -> bool:
    """Compare JSON values exactly, except that ints and floats compare numerically.

    Unlike Python's ``==``, a bool never equals a number (``True != 1``).

    Args:
        a (Any): A JSON-compatible value.
        b (Any): A JSON-compatible value.

    Returns:
        bool: Whether the values are equal.
    """
    return _equal(a, b)


def _equal(a: JsonValue, b: JsonValue) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return float(a) == float(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b
