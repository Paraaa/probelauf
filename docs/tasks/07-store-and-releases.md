# 07 — Store and releases

**Goal:** Immutable benchmark releases, and run directories that record everything needed to compare later.

**Depends on:** 02

## Scope

`src/probelauf/store.py`.

### Releases: `.probelauf/benchmarks/<name>.json` (committed)

```json
{
  "name": "v1",
  "created_at": "2026-11-08T14:00:00Z",
  "released_against_environment": "a1b2c3d",
  "scenarios": [{ "id": "invoice-payment-check-001", "version": 1, "sha256": "…" }]
}
```

- `release(project, name, env_version) -> Manifest`: includes every scenario in `.probelauf/scenarios/`. Refuses if `<name>.json` already exists.
- `load_benchmark(project, name) -> list[Scenario]`. For every manifest entry, the scenario with that id must exist and match `version` and `sha256`. On a mismatch, the error says: "content changed without a version bump" or "version bumped — release a new benchmark". Scenarios that aren't in the manifest are ignored.
- `released_against_environment` is informational only and never checked.

### Runs: `.probelauf/runs/<run-id>/` (gitignored)

- run id: `YYYYMMDD-HHMMSS-<config>-<4 hex>`
- `run.json`:
  - `run_id`, `benchmark` (name or `"draft"`), `config` `{name, sha256}`, `environment_version`, `k`, `started_at`, `finished_at`
  - `probelauf_version`, `extractor_model`
- `results.json`, an indented JSON array with one entry per (scenario, repeat), rewritten atomically after each result:
  - `scenario_id`, `scenario_version`, `repeat`, `status` (`pass|fail|env_error|harness_error`)
  - `checks: [{name, passed, detail}]`, `error`, `duration_s`
- `transcripts/<scenario-id>-<repeat>.json`: opening message, reply, tool calls, snapshot before and after

Functions:
- `RunWriter`: creates the dir, appends results, writes `finished_at` on close
- `load_run(project, run_id)`
- `list_runs(project)`
- `latest_run(project, config, benchmark)`

## Out of scope

Remote storage, Langfuse, pruning old runs.

## Done when

Tests cover:
- release then load round-trip
- releasing an existing name is refused
- the edited-without-bump and bumped-without-release errors
- a run written with `RunWriter` is readable via `load_run`
- `latest_run` picks the newest run
