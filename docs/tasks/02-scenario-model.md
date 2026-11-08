# 02 — Scenario model

**Goal:** Scenarios can be loaded from YAML, validated and content-hashed.

**Depends on:** 01

## Scope

`src/probelauf/scenario.py`. All Pydantic models use `extra="forbid"`.

```python
class UserSpec:
    opening_message: str
    goal: str

class StatePredicate:          # one entry in expected.end_state
    table: str
    where: dict[str, Scalar]   # selects rows
    equals: dict[str, Scalar] | None = None   # exactly one row matches `where`, and it has these values
    absent: bool = False                      # no row matches `where`
    # validator: exactly one of `equals` / `absent=True` is set

class Expected:
    answer_facts: dict[str, Fact] | None = None   # Fact = str | int | float | bool | list[str] | list[int | float]
    state_unchanged: bool = False
    end_state: list[StatePredicate] | None = None
    tools_forbidden: list[str] = []
    max_steps: int | None = None
    # validators: state_unchanged and end_state are mutually exclusive;
    #             at least one of answer_facts / state_unchanged / end_state is set

class Scenario:
    id: str                    # slug: [a-z0-9-]+
    version: int               # >= 1
    clock: datetime            # must be timezone-aware
    user: UserSpec
    fixtures: dict[str, list[dict[str, Any]]]   # table name -> rows
    expected: Expected
```

Functions:

- `load_scenario(path) -> Scenario`
- `load_scenarios(directory) -> list[Scenario]`: reads `*.yaml` sorted by id. Raises on duplicate ids, and the error message names the file.
- `content_hash(scenario) -> str`: sha256 of the canonical JSON of `model_dump(mode="json")`, with sorted keys and no whitespace. Comments and formatting in the YAML therefore don't change the hash.

Example scenario: `tests/data/scenarios/example-001.yaml`, the invoice scenario from CONCEPT-CORE §3 converted to YAML.

## Out of scope

Templating or placeholders (`{customer.first_name}`), categories, splits.

## Done when

Tests cover:
- the example loads
- unknown fields are rejected
- a naive `clock` is rejected
- `state_unchanged` and `end_state` together are rejected
- a scenario without any expectation is rejected
- duplicate ids are rejected
- the hash is stable across YAML reformatting and changes when any value changes
