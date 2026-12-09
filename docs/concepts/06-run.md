# 6. Run

A **run** executes a set of scenarios **k times each** with one agent config, grades every attempt, and stores everything on disk.

```bash
uv run probelauf run --config baseline --benchmark v1 -k 3
```

## What a run covers

| Option | Meaning |
|---|---|
| `--config NAME` | The agent config from `.probelauf/configs/NAME.yaml`. Required. |
| `--benchmark NAME` | Run a released benchmark. Without it, it's a **draft run** over the current scenarios. |
| `-k N` | Repeats per scenario. Default: `k` from `probelauf.toml` (3). |
| `--only GLOB` | Only scenarios whose id matches, e.g. `--only 'cancel-*'`. |

Draft runs are for writing and debugging scenarios. Only runs of a released benchmark can be compared (see [Benchmarks and versioning](07-benchmarks.md)).

## The loop

```
env = make_environment()
agent = make_agent(config)
env.setup()
for each scenario:
    for repeat in 1..k:
        env.reset(scenario)                                 # exception → ResetError
        before = env.snapshot()                             # exception → SnapshotError
        turn = agent.send(message, env.mcp_servers(), max_steps, history)  # → AgentError
        after = env.snapshot()                              # exception → SnapshotError
        checks = grade(scenario, turn, before, after)       # exception → GradingError
        store result and transcript
env.teardown()                                              # always
```

`max_steps` is the scenario's `expected.max_steps`, or `max_steps_default` from `probelauf.toml` (10).

## Result statuses

Every attempt gets one status:

| Status | Meaning |
|---|---|
| `pass` | every check passed |
| `fail` | at least one check failed: the agent got it wrong |
| `error` | the environment, the agent adapter or grading raised, e.g. the model server or the extractor was unreachable |

**Errors never count as agent failures.** They're recorded and the run continues with the next attempt. The result keeps the error's type next to its message, and the type says what raised: `ResetError` or `SnapshotError` for the environment, `AgentError` for the agent adapter, `GradingError` for grading. The message names the exception behind it (`AgentError: JSONDecodeError: …`). `probelauf show` and `compare` count errors by type. An agent that crashes is an `AgentError`, not a `fail`: the adapter can't reliably tell a bug in the agent from a failing model server. When comparing runs, errors are left out of the classification. Too many of them make the comparison invalid.

If `env.setup()` itself fails, the run stops with a `SetupError`, and teardown still runs. All error classes are listed under [Errors](errors.md).

## Progress output

One line per attempt, on stderr; in a terminal a progress bar with the time left sits below the lines until the run ends. Then the run's summary:

```
run 20260312-100000-baseline-6f95  3 scenario(s) × 2, config baseline
✓ pass   cancel-order-001 #1  8.1s
✓ pass   cancel-order-001 #2  7.4s
✗ fail   unshipped-orders-last-week-001 #1  12.3s  failed: answer_facts
✓ pass   unshipped-orders-last-week-001 #2  11.8s
✓ pass   unknown-customer-001 #1  5.2s
⚠ error  unknown-customer-001 #2  0.4s  AgentError: APIConnectionError: Connection error.
╭─ run ────────────────────────────────────────────────────────────────────╮
│ run        20260312-100000-baseline-6f95  complete                       │
│ config     baseline@1aa0195                                              │
│ benchmark  v1                                                            │
│ env        a1b2c3d4e5f6                                                  │
│ extractor  my-extractor-model                                            │
│ k          2                                                             │
│ result     success rate 80%  pass^k 50%  errors 1                        │
│ usage      steps/attempt 2.0  tokens/attempt 1,800  time/attempt (s) 9.0 │
│ errors     1× AgentError                                                 │
╰──────────────────────────────────────────────────────────────────────────╯
```

## Ctrl-C

Ctrl-C stops a run cleanly. The results written so far stay on disk, the environment is torn down, and the run is marked `"interrupted": true`. Interrupted runs are never picked as a comparison baseline.

## What gets stored

Each run gets a directory `.probelauf/runs/<run-id>/`. The run id is `YYYYMMDD-HHMMSS-<config>-<4 hex>` in UTC, e.g. `20260312-100000-baseline-6f95`. `runs/` is gitignored.

```
.probelauf/runs/20260312-100000-baseline-6f95/
├── run.json                       metadata
├── results.json                   one entry per scenario and repeat
└── transcripts/
    ├── cancel-order-001-1.json    one per scenario and repeat
    └── ...
```

**`run.json`** records everything needed to compare this run later, including the **three axes**: benchmark, agent config and environment.

```json
{
  "run_id": "20260312-100000-baseline-6f95",
  "benchmark": "v1",
  "config": { "name": "baseline", "sha256": "1aa01950..." },
  "environment_version": "a1b2c3d4e5f6...",
  "k": 3,
  "started_at": "2026-03-12T10:00:00Z",
  "finished_at": "2026-03-12T10:01:05Z",
  "interrupted": false,
  "probelauf_version": "0.1.0",
  "extractor_model": "my-extractor-model"
}
```

`finished_at` is `null` while the run is going, or if it crashed.

**`results.json`** is an indented JSON array:

```json
[
  {
    "scenario_id": "cancel-order-001",
    "scenario_version": 1,
    "repeat": 1,
    "status": "pass",
    "checks": [
      { "name": "answer_facts", "passed": true, "detail": null, "data": { "extracted": { "cancelled": ["ORD-18"] } } },
      { "name": "max_steps", "passed": true, "detail": "2 ≤ 4", "data": null }
    ],
    "error": null,
    "error_type": null,
    "duration_s": 8.1
  }
]
```

**A transcript** holds everything that happened in one attempt: the opening message, the reply, every tool call with arguments and result, the snapshots before and after, and the extracted facts. It's the first place to look when a scenario fails. `probelauf show RUN SCENARIO` prints it readably.

All three files are written atomically (temp file, then rename), and `results.json` is rewritten after every attempt. A crash leaves valid files with everything up to that point.

## Looking at runs

```bash
uv run probelauf runs                                  # all runs, oldest first
uv run probelauf show baseline@v1                      # summary of the latest baseline run on v1
uv run probelauf show baseline@v1 cancel-order-001     # checks, tool calls, reply, facts, state diff
uv run probelauf show baseline@v1 --failed             # every attempt that didn't pass
uv run probelauf show baseline@v1 cancel-order-001 -r 2   # one repeat
```

`config@benchmark` means the newest **complete** run (finished, not interrupted) of that config on that benchmark. A run id works everywhere too.

## In the code

- [`running/run.py`](../../src/probelauf/running/run.py): `run()` loads the config and scenarios and builds the adapters; `run_scenarios()` is the loop, taking ready-made adapters and a `runs_dir`, so it also works without a project
- [`project/store.py`](../../src/probelauf/project/store.py): `RunWriter`, `load_run()`, `load_transcript()`, `list_runs()`, `latest_run()`, and the `RunInfo`, `Result`, `Check` and `Transcript` models
