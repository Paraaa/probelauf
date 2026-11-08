# 08 — Runner

**Goal:** Execute scenarios k times against an agent config and environment, and record everything.

**Depends on:** 03, 07

## Scope

`src/probelauf/run.py`.

```python
def run(project: Project, config_name: str, benchmark: str | None = None,
        k: int | None = None, scenario_filter: str | None = None) -> str:   # returns run_id
```

- `benchmark=None` → draft run over `.probelauf/scenarios/` (`benchmark: "draft"`).
- `scenario_filter`: a glob on the scenario id, useful while writing scenarios.
- Flow:
  ```
  env.setup()
  for scenario, for repeat in 1..k:
      env.reset(scenario)                 # exception → env_error, skip to next
      before = env.snapshot()
      turn = agent.send(opening_message, env.mcp_servers(), max_steps)   # exception → harness_error
      after = env.snapshot()
      checks = grade(scenario, turn, before, after)      # task 09; empty list until then
      write result + transcript
  env.teardown()                          # always, also on Ctrl-C
  ```
- `max_steps` comes from `scenario.expected.max_steps`, falling back to `run.max_steps_default`. The agent receives it as a hard limit.
- Progress output: one line per result, e.g. `invoice-payment-check-001 #2  pass  4.1s`.
- Ctrl-C stops the run cleanly. Results written so far stay; `run.json` gets `"interrupted": true`.

## Out of scope

Parallelism, retries, timeouts per scenario (later; for now rely on `max_steps`).

## Done when

Tests with the fakes cover:
- k repeats produce k result lines per scenario
- an exception in `reset` yields `env_error` and the run continues
- an exception in `send` yields `harness_error`
- `teardown` is called on failure
- the transcript contains both snapshots

Manually: a draft run of the invoicing example with one scenario works.
