"""Constants of the running stage: fact extraction and grading."""

import re

EXTRACTOR_SYSTEM_PROMPT = (
    "You extract facts from an assistant's reply to a user's question. "
    "Report only what the reply states. If the reply doesn't state a field, use null. "
    "Don't judge whether the reply is correct and don't use outside knowledge. "
    "Give bare values: a text or list item is just the identifier, name or value itself, "
    "without labels, amounts, dates or descriptions around it. For example, from "
    "'Order A-17 (12 items) has shipped' an identifier is 'A-17', not 'Order A-17'. "
    "Respond with a single JSON object and nothing else."
)
"""Instruction for the extractor model."""

ABS_TOLERANCE = 0.01
"""Numbers match if they differ by at most this much, e.g. rounded amounts ..."""

REL_TOLERANCE = 1e-6
"""... or by at most this fraction of the larger value."""

CODE_FENCE_PATTERN = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)
"""A Markdown code fence around JSON, which local models sometimes add."""

MISSING = "<missing>"
"""Shown in check details for a column the row doesn't have."""

MAX_DIFF_LINES = 20
"""Diff lines shown in a failed ``state_unchanged`` check before the rest is summarized."""
