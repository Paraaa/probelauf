# 1. Overview

## What Probelauf does

Probelauf is a regression-testing framework for **tool-using LLM agents**: agents that answer users by calling tools, such as an MCP server in front of a database.

You change something: the system prompt, a tool description, the model, the server. Probelauf tells you **per scenario** what the change broke or fixed, and gives CI an exit code.

It does that without asking an LLM whether the agent was "good". Every verdict comes from data:

- the **state** of the system after the agent ran (database rows, captured side effects)
- the **tool calls** the agent made
- the **facts** stated in the reply. An LLM reads these out of the free text, but code compares them with the expected values.

## The core loop

One scenario, one repeat:

```
            ┌──────────── scenario ─────────────┐
            │ fixtures + clock   user message    │ expected outcome
            ▼                        │           │
  Environment.reset()                │           │
            │                        ▼           │
  snapshot "before" ──►  AgentUnderTest.send()   │
                                     │           │
                          reply + tool calls     │
                                     │           │
  snapshot "after"  ◄────────────────┘           │
            │                                    ▼
            └──────────────►  grade()  ◄──── checks
                                 │
                       pass / fail per check
                                 │
                        stored in the run
```

A **run** repeats this for every scenario, **k** times each, because LLM agents are nondeterministic. Two runs of the same benchmark can then be **compared**, and the comparison turned into a **gate** decision.

## Vocabulary

| Term | Meaning |
|---|---|
| **Scenario** | A start state (fixtures and a frozen clock), a user message, and the expected outcome. One YAML file. |
| **Fixtures** | The rows the database is seeded with before the agent starts. |
| **Distractor** | A fixture row placed to catch a sloppy agent, e.g. an open invoice just outside the requested date range. |
| **Check** | One deterministic test of the outcome: `answer_facts`, `state_unchanged`, `end_state[i]`, `tools_forbidden` or `max_steps`. |
| **Environment** | The system under test (servers, database, clock), wrapped by an adapter you write. |
| **Agent under test** | Your agent, wrapped by an adapter you write. It gets a message and returns a reply and its tool calls. |
| **Agent config** | One variant of your agent, e.g. `baseline.yaml` or `degraded.yaml`. Probelauf treats its content as opaque and records its hash. |
| **Run** | Every scenario × k repeats with one agent config. Stored under `.probelauf/runs/<run-id>/`. |
| **Benchmark** | An immutable, released set of scenarios, e.g. `v1`. Results are only comparable within one benchmark. |
| **Draft run** | A run over the current, unreleased scenarios. Useful while writing scenarios; it can't be compared. |
| **Gate** | The decision derived from comparing a baseline run with a candidate run: `0` pass, `1` review, `2` block, `3` invalid. |

## What is deterministic and what isn't

| Part | Deterministic? |
|---|---|
| The agent | No. That's why every scenario runs k times. |
| The environment | Yes: reset, seeded fixtures, frozen clock, side effects captured in an outbox. |
| Hard checks (state, tools, steps) | Yes, plain code. |
| Fact extraction | An LLM reads the reply, at temperature 0, without seeing the expected values. Code does the comparison. |
| Compare and gate | Yes, plain code over stored results. |

## Module map

Everything lives in `src/probelauf/`. The public API is re-exported from `probelauf`.

| Module | Role |
|---|---|
| `scenario.py` | The scenario model, loading YAML, the content hash |
| `adapters.py` | The two protocols you implement, plus `McpServer`, `ToolCall`, `AgentTurn`, `Snapshot` |
| `config.py` | Finding and loading `.probelauf/probelauf.toml`, adapter factories, agent configs |
| `run.py` | The runner: setup, then reset → send → snapshot → grade per repeat, then teardown |
| `grade.py` | The hard checks and the snapshot diff |
| `extract.py` | Fact extraction for `answer_facts` |
| `store.py` | Benchmarks and runs on disk |
| `compare.py` | Comparing two runs, metrics, the gate |
| `report.py` | The text report for `compare` and `gate` |
| `cli.py` | The `probelauf` command |

The flow through the modules:

```
cli ──► config (project, adapters) ──► run ──► adapters (your code)
                                        │
                                        ├──► grade ──► extract
                                        └──► store (results, transcripts)

cli ──► store (load runs) ──► compare ──► report
```

## The example system

`examples/invoicing/` is a complete system under test: an invoicing MCP server (SQLite), a support agent built on the OpenAI Chat Completions API, the two adapters, and ten scenarios in `.probelauf/`. It's how Probelauf is developed and tested, and the reference for connecting your own system. Later pages use it throughout.
