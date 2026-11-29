"""Constants of the comparing stage: warning thresholds and report limits."""

ERROR_SHARE_LIMIT = 0.10
"""A comparison warns if more than this share of a run's results are errors."""

COMPARE_REPORT_VERSION = 1
"""Version of the :class:`~probelauf.comparing.formats.CompareReport` shape, bumped on
incompatible changes."""

DETAIL_LINES = 3
"""Lines of a failing check's detail shown per check."""

MAX_REPEAT_LINES = 10
"""Failing repeats listed per run and scenario before the rest is summarized."""
