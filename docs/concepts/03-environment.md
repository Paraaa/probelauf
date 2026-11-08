# 3. Environment

The **environment** is the system your agent works on: the MCP servers it calls, and whatever is behind them, such as a database, an API or files. Together with the agent, it's the *system under test*.

Probelauf doesn't know anything about your system. You wrap it in an **environment adapter**, a small class that lets Probelauf put the system into a known state, point the agent at it, and look at it afterwards.

## Why it must be controllable

A scenario only means something if every attempt starts from exactly the same world. Four things get in the way in a normal system:

| Problem | Without control | What the environment must do |
|---|---|---|
| **Leftover state** | Attempt 1 cancels an order. Attempt 2 finds it already cancelled and behaves differently. | **Reset** to empty and **seed** the scenario's fixtures before every attempt. |
| **Time** | "Last week", deadlines and every timestamp the system writes change with the real clock. | **Freeze the clock** at the scenario's `clock`. |
| **Side effects** | Sending an email reaches a real customer. And afterwards there's nothing to check. | **Capture** side effects instead of executing them, e.g. in an outbox table. |
| **Invisible results** | You can't grade what you can't see. | **Snapshot** the relevant state, before and after the agent's turn. |

This is the pattern a system needs to be testable at all, not something special for Probelauf. An injectable clock and a capture mode for side effects make a system easier to test in every other way too.

## Typical implementations

| Need | Typical implementation |
|---|---|
| Reset + seed | Delete all rows and insert the fixtures, or restore a database snapshot and run a seeder. One seeder per entity type. Reject unknown tables and columns, so a typo in a fixture fails loudly. |
| Frozen clock | Route every "now" in the system through one function. That function reads an injected value (a config entry, an environment variable, a one-row table) and falls back to the real time. In containers, `libfaketime` works without code changes. |
| Captured side effects | Email, payments and third-party calls write a record to an outbox (a table, a file) instead of executing. The outbox becomes part of the snapshot. |
| Reset visible to a running server | Don't cache state across requests, or provide a way to invalidate the cache. |

## Real system, not a mock

The environment is your **real local stack**: the real MCP server, the real data model, the real tool descriptions. Probelauf doesn't simulate tools. That way a run tests what you'd actually ship, including the tool descriptions the model reads and the errors the server returns.

## The contract

An environment adapter implements six methods (the `Environment` protocol in [`adapters.py`](../../src/probelauf/adapters.py)):

| Method | When Probelauf calls it | What it must do |
|---|---|---|
| `setup()` | once, at the start of a run | start the servers, create an empty data store |
| `reset(scenario)` | before every attempt | clear all state, seed `scenario.fixtures`, freeze the clock at `scenario.clock` |
| `mcp_servers()` | before every attempt | return the endpoints the agent should connect to |
| `snapshot()` | right after reset, and after the agent's turn | return the state as `{table: [rows]}`, without volatile fields |
| `version()` | once per run | return a version string for the system's code, e.g. a git commit |
| `teardown()` | once, at the end, always | stop the servers and clean up; must be safe to call twice |

The lifecycle of one run:

```
setup()
│
├── scenario A, repeat 1:  reset(A) → snapshot() → [agent works] → snapshot()
├── scenario A, repeat 2:  reset(A) → snapshot() → [agent works] → snapshot()
├── scenario B, repeat 1:  reset(B) → ...
│
teardown()        ← also on errors and Ctrl-C
```

The servers keep running for the whole run. Only the **data** is reset between attempts, in place. That's much faster than restarting everything for every attempt, but it requires that the running server sees the reset.

## The snapshot

A snapshot is a plain dictionary, table name → list of rows:

```python
{
    "customers": [{"id": "C-1", "name": "Jane Doe"}],
    "orders":    [{"id": "ORD-18", "status": "cancelled", "cancelled_at": "2026-03-12T10:00:00Z"}],
    "outbox":    [{"kind": "email", "template": "order_cancelled", "order_id": "ORD-18",
                   "created_at": "2026-03-12T10:00:00Z"}],
}
```

A few rules make snapshots useful:

- **Leave out volatile fields:** values that differ between attempts for reasons that don't matter, such as generated ids or real timestamps. Otherwise `state_unchanged` would fail on noise. Values that come from the frozen clock are *not* volatile, so they stay.
- **Sort rows** by a stable key, so two identical states produce identical snapshots.
- **Flatten what you want to check.** `end_state` predicates match single values per column. If your system stores something nested, e.g. a JSON payload in an outbox row, put the fields you care about into their own columns in the snapshot.
- **Include the outbox.** Captured side effects are part of the state that gets graded.

The adapter decides all of this, because only it knows the system. Probelauf has no ignore rules of its own.

## The version

`version()` identifies the **code** of the system under test, so a comparison can tell whether the environment changed between two runs. Typically it's the git commit of the system's code, plus a `-dirty` marker for uncommitted changes.

It should change only when code that affects behaviour changes. Compute it from the code that runs, not from the whole repository: scenarios and agent configs are separate axes (see [Benchmarks and versioning](07-benchmarks.md)), and tests and docs don't change behaviour.

## Limits today

- **One instance, sequential.** Scenarios run one after another on the same environment. Parallel runs would need one environment per worker.
- **Real stack only.** There are no mock or replay environments yet.

## Reference implementation

`InvoicingEnvironment` in [`examples/invoicing/`](../../examples/invoicing/README.md) implements this contract for an MCP server on SQLite: a one-row clock table, an outbox table, an in-place reset, and a git-based version.
