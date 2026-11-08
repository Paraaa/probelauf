# Tasks — Core v0.1

Implementation plan for core v0.1. The package as built is documented in [../concepts/](../concepts/README.md). Work through the tasks in order; each one lists its dependencies.

## Order

| # | Task | Depends on | Status |
|---|---|---|---|
| 01 | [Project setup](01-project-setup.md) | – | done |
| 02 | [Scenario model](02-scenario-model.md) | 01 | done |
| 03 | [Adapter protocols and wiring](03-adapter-protocols.md) | 02 | done |
| 04 | [Invoicing MCP server](04-invoicing-mcp-server.md) | 01 | done |
| 05 | [Invoicing agent](05-invoicing-agent.md) | 04 | done |
| 06 | [Invoicing adapters](06-invoicing-adapters.md) | 03, 05 | done |
| 07 | [Store and releases](07-store-and-releases.md) | 02 | done |
| 08 | [Runner](08-runner.md) | 03, 07 | done |
| 09 | [Hard-check grading](09-grading-hard-checks.md) | 08 | done |
| 10 | [Fact extraction](10-fact-extraction.md) | 09 | done |
| 11 | [Compare and gate](11-compare-and-gate.md) | 09 | done |
| 12 | [CLI](12-cli.md) | 07, 08, 11 | done |
| 13 | [Invoicing scenarios and first benchmark](13-invoicing-scenarios.md) | 06, 10, 12 | todo |

```
01 ─┬─ 02 ─┬─ 03 ─────────┬─ 06 ─┐
    │      └─ 07 ─┐       │      │
    └─ 04 ─ 05 ───┼───────┘      │
                  └─ 08 ─ 09 ─┬─ 10 ─┐
                              └─ 11 ─┴─ 12 ─ 13
```

Tasks 01–08 produce a runnable `reset → agent → snapshot` loop on the invoicing example as early as possible. You'll see real agent behaviour before the evaluation side is polished.

Task 13 is the end-to-end acceptance test for the whole core: a deliberately worse config must be caught by the gate.

## Decisions

Agreed while planning (2026-11-08):

- **Examples.** Each system under test lives in `examples/<name>/` as its own uv workspace member with its own README. Invoicing comes first; ticketing and medical advisory come later.
- **Example stack.** `MCPServer` (official `mcp` SDK 2.x; formerly FastMCP) + SQLite, served over streamable HTTP on localhost.
- **Environment control.** The server runs for the whole run. `reset()` clears and seeds the DB in place. The clock comes from a `_probelauf_clock` table, and side effects go to an `outbox` table. `snapshot()` reads the tables directly.
- **Agent.** The OpenAI Python SDK with a configurable `base_url` (works with OpenAI, Ollama, vLLM and LM Studio) and a hand-written tool loop over a local MCP client. The agent adapter reports tool calls.
- **Fact extraction.** A separate extractor model config. The JSON schema is derived from `expected.answer_facts`, and the extractor never sees the expected values. Comparison happens in code.
- **Storage.** Files only. Scenarios are YAML. A release manifest lists `(id, version, sha256)` plus an informational `released_against_environment`. Run results go to `.probelauf/runs/`.
- **Three axes per run.** Benchmark version, agent config (name + hash) and environment version are recorded independently. `compare` requires the same benchmark only and reports which other axis changed.
- **Project folder.** Everything Probelauf owns lives in `.probelauf/` at the root of the system under test, separate from its code: `probelauf.toml`, `scenarios/`, `configs/`, `benchmarks/` (committed) and `runs/` (gitignored). Probelauf finds it by searching upwards from the current directory, like git. Decided 2026-11-08, after tasks 01–06.
- **Wiring.** `.probelauf/probelauf.toml` references adapter factories as `module:function`. Configs are opaque YAML files passed to `make_agent(config)`.
- **Layout.** Flat modules in `src/probelauf/` with a public API in `__init__.py`. Typer, pytest and ruff. The core is synchronous and runs sequentially.
- **Gate exit codes.** `0` pass, `1` review, `2` block, `3` invalid comparison.

Defaults chosen during task writing (open to change):

- `steps` = number of tool calls, so it's independent of the agent's internals.
- When the invoicing agent hits `max_steps`, it gets one last model turn with `tool_choice="none"`, so a scenario solvable in exactly `max_steps` calls can still be answered. Tool calls beyond the budget aren't executed.
- Snapshots exclude volatile fields; the environment adapter handles this, so there are no diff-ignore rules in the core.
- Result statuses: `pass`, `fail`, `env_error`, `harness_error`. Errors never count as agent failures.
- `load_benchmark` ignores scenario files that aren't in the release, including broken ones, so a half-written draft doesn't block runs of released benchmarks. Broken files are named only if a released scenario is missing.
- The runner's loop is the public `run_scenarios(project, env, agent, config, scenarios, ...)`. `run()` only loads the config and scenarios and builds the adapters, so tests pass fakes straight in. The default grader is `grade.grade`.
- Checks are stored as `store.Check` (name, passed, detail); task 09's `CheckResult` is that same class, not a second one.
- Value comparison in checks is type-aware: ints and floats compare numerically (`1 == 1.0`), but a bool never equals a number (`True != 1`, unlike Python's `==`).
- `state_unchanged` diffs match rows by `id` when every row has a unique one, otherwise by position.
- Run results are stored as an indented `results.json` array instead of `results.jsonl`, so they're readable. It's rewritten atomically after each result, so a crash leaves a valid file.
- A scenario with `answer_facts` but no fact extractor is an error (`harness_error` in a run), never a silent skip. `run()` builds the extractor from `PROBELAUF_EXTRACTOR_*` only when some scenario needs it.
- The extractor is told to give bare values (the ID or name itself, no labels, amounts or descriptions around it), with a neutral example from another domain. Without that, gemma returned `"INV-1043 (899.00 EUR)"` and `"Invoice INV-1043"` for ID lists, failing correct answers. The extracted facts go into `Check.data` of the `answer_facts` check and into the transcript.
- `compare` and `gate` take loaded `Run` objects and are pure functions, so they're tested on runs built in memory. The gate's reasons list only the rule that decided. A candidate with no results is invalid.
- CLI errors print one `error: ...` line and exit `1`; for `gate` they exit `3` (invalid), so CI never mistakes a broken setup for a review. `show` accepts `config@benchmark` like `compare` and `gate`. `validate` reports benchmarks whose scenarios moved on as warnings, since bumping a version is how a release gets retired.
- `latest_run` returns only complete runs (finished, not interrupted), so a partial run never becomes a baseline.
- The frozen clock reaches the agent via a `get_current_date` tool on the server, not via the agent's prompt.

## Deferred

CI integration, multi-turn user simulator, parallel runs, mock and replay environments, environment version pinning, noise band, rubrics, categories, trace-based drafting, optimizer, and the ticketing and medical examples.
