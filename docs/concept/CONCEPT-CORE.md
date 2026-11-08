# Probelauf — Core Concept

**Trial runs for your agents before they meet real users.**

Probelauf runs your tool-using agent against versioned, fixture-seeded scenarios, grades the end state deterministically, and tells you per scenario what a change broke or fixed.

> Status: core concept, v0.2 · November 2026 · condensed from [CONCEPT.md](CONCEPT.md)

---

## 1. Problem

After every change to prompts, tool descriptions or models, teams running agents in production ask:

- Did this change make the agent better, or break something elsewhere?
- Did a provider-side model update change behavior without any change on our side?
- Where exactly does the agent fail?

Spot checks and gut feeling don't answer these reliably. Answering them needs three things: scenarios with known correct outcomes, a reproducible environment, and a comparison that separates real changes from noise.

## 2. Core idea

A scenario is a **start state** plus a **user goal**. The agent passes if it reaches the **expected end state**. For read-only requests, the end state is the correct answer plus an unchanged world.

```
start state (seeded fixtures, frozen clock)
   + user goal
   → agent works through tools
   → end state (state snapshot + final answer)
   → graded against expected outcome
```

Ground truth comes from the fixtures and the policy, not from an LLM's opinion and not from what the agent did in a trace.

## 3. Scenario format

```jsonc
{
  "id": "invoice-payment-check-001",   // stable across benchmark versions
  "version": 1,                        // bumped when this scenario changes
  "clock": "2026-10-14T09:30:00Z",     // frozen "now"

  "user": {
    "opening_message": "Did Mark Weber pay all his invoices from the past three months?",
    "goal": "Know which invoices are unpaid"
  },

  "fixtures": {
    "customers": [{ "id": "C-1182", "name": "Mark Weber" }],
    "invoices": [
      { "id": "INV-1031", "customer_id": "C-1182", "date": "2026-07-20", "status": "paid" },
      { "id": "INV-1043", "customer_id": "C-1182", "date": "2026-08-28", "status": "open" },
      { "id": "INV-1022", "customer_id": "C-1182", "date": "2026-07-10", "status": "open" }  // outside window: distractor
    ]
  },

  "expected": {
    "answer_facts": { "unpaid": ["INV-1043"], "all_paid": false },
    "state_unchanged": true,           // or "end_state": predicates on the snapshot
    "tools_forbidden": ["send_reminder"],
    "max_steps": 6
  }
}
```

Rules:

- **Expected outcomes come from the data and the policy**, not from a trace.
- **Trajectory checks stay loose.** Forbid harmful calls; don't require one exact tool sequence.
- **Distractors make tests useful.** Records just outside a filter catch agents that skip the filter.

## 4. Interfaces

The core needs two adapters from the user:

```python
class AgentUnderTest(Protocol):
    def send(self, message: str, mcp_servers: list[McpServer], max_steps: int) -> AgentTurn: ...   # reply + tool calls

class Environment(Protocol):
    def version(self) -> str: ...               # git sha, tag or schema hash
    def setup(self) -> None: ...                # start servers once per run
    def reset(self, scenario) -> None: ...      # clean state, seed fixtures, freeze clock
    def mcp_servers(self) -> list[McpServer]: ...  # endpoints the agent connects to
    def snapshot(self) -> dict: ...             # state for grading
    def teardown(self) -> None: ...
```

### Environment: the real local stack

The first environment is the **real local MCP servers** with their real backend, wrapped by the `Environment` adapter. No mock is needed. The local stack has to support:

| Need | Typical implementation |
|---|---|
| Reset + seed | DB snapshot restore plus a seeder that loads the scenario fixtures |
| Snapshot | Read the relevant tables after the run |
| Frozen clock | Injected "now" via config/env var, or `libfaketime` in the container |
| Captured side effects | Email, payments and third-party APIs switched to capture mode; captured calls become grading signals |
| Isolation | Not needed at first; run scenarios sequentially on one instance |

Per entity type, a person writes a seeder once. Diff-ignore rules (timestamps, generated IDs) live next to it.

## 5. Grading

Only hard, deterministic checks:

| Check | How |
|---|---|
| `answer_facts` | LLM extracts claims from the answer into JSON; code compares them to expected facts |
| `end_state` / `state_unchanged` | Predicates on the snapshot, or snapshot before == after |
| `tools_forbidden` | No forbidden calls, including captured side effects |
| `max_steps` | Steps ≤ budget |

A run **passes** only if all checks pass. The only LLM use is fact extraction, which is a narrow task and not a judgment of correctness.

## 6. Comparison

LLM agents are nondeterministic, so every scenario runs **k times** per configuration.

- **Task success rate:** share of scenarios solved.
- **pass^k:** share of scenarios solved in all k runs.
- **Per scenario**, baseline vs. candidate:
  - **broke:** passed in all baseline runs, fails in all candidate runs
  - **fixed:** the reverse
  - anything mixed counts as noise
- **Gate** (CI exit code):
  - forbidden tool call → **block**
  - any *broke* → **review**
  - otherwise → **pass**

## 7. Versioning

- A released benchmark version is **immutable**. Every change creates a new version.
- Scores are compared **only within one version**.
- A version records the scenario references `(id, version, sha256)` and, for traceability only, `released_against_environment` (the environment version at release time). The environment version is never enforced.
- Every run records three independent axes: benchmark version, agent config (name + hash) and environment version. `compare` requires the same benchmark and reports whether the config, the environment or both changed. That way an environment update (e.g. new tool descriptions in the MCP server) can be tested on the same benchmark.
- On each new version, re-run the current production config first as the new baseline.

## 8. CLI

```bash
probelauf run --benchmark v1 --config prod-v12 -k 3
probelauf compare prod-v12 candidate --benchmark v1
probelauf gate prod-v12 candidate        # exit code for CI
probelauf release v2
```

## 9. Done when

30–50 hand-written scenarios, based on real support requests, run against the local stack and gate changes in CI.

---

## 10. Extensions (later, each justified by a limitation of the core)

- **Scenario drafting from traces.** Sample negative and positive traces, anonymize them, draft scenarios with an LLM, and send them to a human review queue. Useful once hand-writing scenarios becomes the bottleneck.
- **Tool-graph generation.** Sample valid tool chains from MCP schemas and execute them against seeded data for ground truth by construction. Useful for large systems with many tools.
- **Scenario archetypes.** Read-only, mutation, policy-gated, ambiguity, error handling, out-of-scope, each with a generic grader. Useful for measuring coverage.
- **User simulator.** Multi-turn conversations driven by a persona and hidden knowledge. Useful once single-message scenarios stop being enough.
- **Additional environments.** *Mock* MCP servers for fast runs, for CI without the stack, for optimizer sweeps and for provoked tool errors. *Replay* from recorded traces for very cheap regression checks; it breaks when the agent takes a new path.
- **Parallel runs.** One stack instance per worker, or tenant separation.
- **Noise band and soft scores.** Measured run-to-run noise for gating on aggregate drops; LLM rubrics for tone, calibrated against user feedback.
- **Categories.** Per-category breakdowns using the production tagger; check that benchmark success moves with live feedback.
- **Benchmark operations.** Anchor set, staging pool, monthly releases, train/validation/held-out splits.
- **Optimization.** GEPA adapter for prompts and tool descriptions. Its output is a proposal for human approval, never auto-deployed.
- **UI.** A web console for sharing results with non-engineers.

The full detail for each extension is in [CONCEPT.md](CONCEPT.md).
