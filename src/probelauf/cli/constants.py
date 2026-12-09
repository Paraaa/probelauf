"""Constants of the command line: colours, symbols, widths and report limits."""

STYLES = {
    "good": "green",
    "bad": "red",
    "warn": "yellow",
    "muted": "bright_black",
    "title": "bold #ff6b3d",
    "id": "bold",
}
"""Rich styles by meaning: red is worse or forbidden, yellow needs attention, green is
better, grey is secondary. The brand orange only marks headings, never a meaning."""

STATUS_STYLES = {"pass": "good", "fail": "bad", "error": "warn", "skipped": "muted", "?": "muted"}
"""Style of each attempt or validation status."""

STATUS_SYMBOLS = {"pass": "✓", "fail": "✗", "error": "⚠", "skipped": "–", "?": "?"}
"""Symbol of each status, so the output reads without colour too."""

PIPE_WIDTH = 100
"""Columns used when stdout or stderr isn't a terminal, e.g. in CI logs and the docs."""

DETAIL_LINES = 3
"""Lines of a failing check's detail shown per check in ``compare``."""

MAX_REPEAT_LINES = 10
"""Failing repeats listed per run and scenario in ``compare`` before the rest is summarized."""

VALUE_CHARS = 160
"""Characters of a tool's arguments or result shown in ``show`` before it's cut."""

ERROR_CHARS = 120
"""Characters of a rejected draft attempt's error shown in the ``draft`` progress."""
