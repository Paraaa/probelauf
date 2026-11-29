"""Constants of the drafting stage: drafter prompt, limits and review files."""

import re

DRAFTER_SYSTEM_PROMPT = """\
You help turn a recorded production conversation (a trace) into a regression test for a \
tool-using support agent. Reply with one JSON object only.

The test checks one assistant turn. Its history, the user message under test and the \
records from the trace (the scaffold) are already built. Your part is the judgment: what a \
correct agent does in that turn, according to the policy. The agent in the trace may have \
been wrong, even when the user liked the answer. Never copy its reply or its tool calls.

Fields:
- reference_calls: the tool calls a correct agent makes in the turn under test, with exact \
arguments. They are executed against the fixtures and must succeed, except calls marked \
expect_error: true (e.g. an id that doesn't exist). For relative periods, use the listed \
dates. Empty if a correct agent calls no tool (e.g. it must decline).
- answer_facts: only the facts that answer the user's question, as bare values. Name \
yes/no facts has_... or is_... and give them as booleans; give sets of records as lists of \
ids named after what they are (unpaid: [INV-1]). Never use ids as keys. If the agent must \
ask a clarifying question or decline, give exactly one boolean (asked_which_customer: true, \
declined: true). Null only for pure actions, where the state change is the result: if a \
correct agent changes nothing, give at least one fact, or an agent that does nothing would \
pass.
- extra_fixtures: rows to add, table by table, using only the listed columns and keeping \
the ids and names from the trace:
  1. records the reference calls need that the scaffold lacks (e.g. the customer of an \
invoice);
  2. records the trace's agent never saw. Check its tool arguments for filters the user \
didn't ask for: the records such a filter excluded are probably missing from the trace. \
Add them;
  3. one distractor where a careless agent would go wrong (a record just outside a date \
window, a similar name).
  Never add rows that the tool calls in the history would return: the agent already saw \
those results, and the fixtures must not contradict them.
- guards: for requests that change something, records that must stay as they are, as \
{table, where, equals}. The state change itself is computed; don't describe it.
- archetype, slug (short kebab-case name), goal (one sentence), reasoning (two to four \
sentences: what the user wants, what the trace's agent did right or wrong, why the expected \
outcome follows from the policy).

The writing tools a correct agent doesn't use are forbidden automatically, and max_steps \
is computed."""
"""System prompt for the drafter model."""

RECORDED = "recorded calls"
""":attr:`~probelauf.drafting.draft.DraftResult.model` of a draft made from the recorded calls,
without a model."""

MAX_RESULT_CHARS = 1500
"""Tool results in the trace are cut to this length in the prompt."""

STEP_SLACK = 2
"""``max_steps`` is the number of reference calls plus this."""

SLUG_SEPARATOR_PATTERN = re.compile(r"[^a-z0-9]+")
"""Characters replaced by a hyphen when a slug is turned into a scenario id."""

MIN_MATCHING_FIELDS = 2
"""A result object needs at least this many fields that are columns of a table."""

MIN_MATCHING_SHARE = 0.8
"""Share of a result object's fields that must be columns of the table it's mapped to."""

REVIEW_SUFFIX = ".review.md"
"""Suffix of the evidence file next to each draft YAML."""

REJECTED_FILE = "rejected.jsonl"
"""Rejection log in the drafts directory, one JSON object per line."""

MAX_REJECTIONS_IN_PROMPT = 10
"""How many recent rejection reasons the drafter sees."""
