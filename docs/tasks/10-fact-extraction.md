# 10 — Fact extraction

**Goal:** Grade `answer_facts` by extracting claims from the free-text reply with an LLM and comparing them in code.

**Depends on:** 09

## Scope

`src/probelauf/extract.py`.

- `Extractor`: configured from `PROBELAUF_EXTRACTOR_BASE_URL`, `PROBELAUF_EXTRACTOR_API_KEY` and `PROBELAUF_EXTRACTOR_MODEL`, with `temperature=0`.
- `build_schema(answer_facts) -> JSON schema`. Each key becomes a nullable field typed from the expected value:
  - `bool` → boolean
  - `int`/`float` → number
  - `str` → string
  - `list[str]` → array of strings
  - `list[number]` → array of numbers
- Prompt: the user's question, the agent's reply, and the field names with a short type hint.
  - **The prompt never includes the expected values.**
  - The instruction is "extract what the reply states; use null if it doesn't state it; don't judge correctness".
- Call the model with `response_format={"type": "json_schema", ...}`. If the server rejects the request, fall back to `{"type": "json_object"}` with the schema in the prompt. Validate with Pydantic, retry once on invalid output.
- `compare_facts(expected, extracted) -> CheckResult` (named `answer_facts`):
  - `null` → fail
  - lists are compared as sets, strings are stripped and case-folded
  - numbers use a relative tolerance of `1e-6` or an absolute tolerance of `0.01`
  - bools are compared exactly
  - the detail lists every mismatching field: `unpaid: expected {INV-1043}, got {INV-1043, INV-1022}`
- Extractor failure (network, two invalid outputs) → the result status is `harness_error`, not `fail`.
- The runner writes the extractor model into `run.json`. The extracted JSON goes into the transcript.

## Out of scope

Nested objects, fuzzy or semantic string matching, judge calibration.

## Done when

Tests with a stubbed OpenAI client cover:
- the schema built for each type
- that the prompt doesn't contain the expected values
- the `json_object` fallback
- retry on invalid output
- each comparison rule
- extractor failure → `harness_error`

An e2e test runs the real extractor on three hand-written replies, including one with a missing fact.
