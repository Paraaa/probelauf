"""Constants of the comparing stage: gate rules and report limits."""

ERROR_SHARE_LIMIT = 0.10
"""The comparison is invalid if more than this share of the candidate's results are errors."""

ERROR_STATUSES = ("env_error", "harness_error")
"""Result statuses that are errors, not agent outcomes."""

GATE_NAMES = {0: "pass", 1: "review", 2: "block", 3: "invalid"}
"""Gate exit code to its name."""

GATE_REPORT_VERSION = 1
"""Version of the :class:`~probelauf.comparing.formats.GateReport` shape, bumped on incompatible
changes."""

DETAIL_LINES = 3
"""Lines of a failing check's detail shown per check."""

MAX_REPEAT_LINES = 10
"""Failing repeats listed per run and scenario before the rest is summarized."""
