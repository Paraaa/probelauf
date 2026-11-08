# 09 — Hard-check grading

**Goal:** Deterministic pass/fail for every check except `answer_facts`.

**Depends on:** 08

## Scope

`src/probelauf/grade.py`.

```python
@dataclass
class CheckResult:
    name: str          # "state_unchanged", "end_state[0]", "tools_forbidden", "max_steps", "answer_facts"
    passed: bool
    detail: str        # human-readable reason, shown in reports

def grade(scenario, turn, before, after, extractor=None) -> list[CheckResult]
```

| Check | Passes when | Detail on failure |
|---|---|---|
| `state_unchanged` | `before == after` | a compact diff: table, row key, field `old → new`, added and removed rows |
| `end_state[i]` | `equals`: exactly one row in `after[table]` matches `where` and has the `equals` values. `absent`: no row matches. | which rows matched, and the actual values |
| `tools_forbidden` | no `turn.tool_calls[*].name` is in the list | the offending calls with args |
| `max_steps` | `len(turn.tool_calls) <= max_steps` | the actual count |

- Only the checks that the scenario defines are produced. `max_steps` is only checked if it's set on the scenario.
- `status = pass` only if every check passed.
- Value comparison in `where`/`equals` is exact after JSON normalization, so ints and floats compare equal, e.g. `1 == 1.0`.
- `answer_facts` is a placeholder until task 10 and gets skipped.

## Out of scope

Rubrics, LLM judges, argument predicates (`tool_checks`).

## Done when

Unit tests cover each check's pass and fail cases. A test also checks the `state_unchanged` diff text for a changed field, an added row and a removed row.
