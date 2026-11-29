# Probelauf – Tasks

The plan for v1: eleven steps, each building on the ones before. `[ ]` is open, `[x]` is done. Why the plan looks like this is recorded in [decisions.md](docs/decisions.md#scope-of-v1); what was cut is in [docs/ideas.md](docs/ideas.md). What is already built is listed per module at the end.

**v1 is done when** the whole loop has run with a real model on the invoicing example (draft, review, release, run two configs, compare), a second example system was integrated by the skill, and Probelauf is released on PyPI with its documentation site.

**Effort:** S ≈ ½–1 day · M ≈ 2–4 days · L ≈ 1–2 weeks

| # | Step | Module | Effort |
|---|---|---|---|
| 1 | [Errors per module](#1-errors-per-module) | all | M |
| 2 | [Settings with pydantic-settings](#2-settings-with-pydantic-settings) | llm, cli | S |
| 3 | [Remove the gate, rework `compare`](#3-remove-the-gate-rework-compare) | comparing | M |
| 4 | [Inaction never passes](#4-inaction-never-passes) | core, drafting | S |
| 5 | [Property-based tests](#5-property-based-tests) | all | M |
| 6 | [Built-in trace format](#6-built-in-trace-format) | drafting, project | S |
| 7 | [The whole loop with a real model](#7-the-whole-loop-with-a-real-model) | examples/invoicing | M |
| 8 | [Second example, integrated by the skill](#8-second-example-integrated-by-the-skill) | skills, examples | L |
| 9 | [Documentation](#9-documentation) | docs | M |
| 10 | [GitHub](#10-github) | release | S |
| 11 | [Release 0.1.0](#11-release-010) | release | S |

---

## 1. Errors per module

Know what led to an error, not only that one happened. First, because the later steps build on the new errors and the changed `Result`.

- [x] `ProbelaufError` in `src/probelauf/exceptions.py`, the base of every Probelauf error
- [x] One `exceptions.py` per subpackage; the eleven existing error classes (`ScenarioError`, `ConfigError`, `StoreError`, `RunError`, `ExtractionError`, `TraceError`, `ScaffoldError`, `GroundTruthError`, `DraftError`, `ReviewError`, `LlmError`) move there
- [x] Finer classes where a cause can be told apart, at least for a run: `ResetError`, `SnapshotError`, `AgentError`, `GradingError`
- [x] `Result.error_type`: the error class next to the message; `show` and `compare` group errors by it
- [x] One status `error` instead of `env_error` and `harness_error`: the error class says what raised; an agent crash is an `error`, never a `fail`
- [x] CLAUDE.md: the convention for `exceptions.py`, like `constants.py`

**Done when:** every error is a `ProbelaufError` from an `exceptions.py`, and a run with a crashing agent shows `AgentError` with its cause in `show` and `compare`.

## 2. Settings with pydantic-settings

Model endpoints come from environment variables, read by hand today (`os.environ` in `llm.py`, `python-dotenv` in the CLI). Early, so the later steps already use it.

- [x] One `pydantic-settings` model per endpoint, `PROBELAUF_EXTRACTOR_*` and `PROBELAUF_DRAFTER_*` (`model`, `base_url`, `api_key` as `SecretStr`), reading `.env`
- [x] A missing or invalid setting raises a `ConfigError` that names the variable
- [x] `python-dotenv` goes away in the core; the invoicing agent uses the same approach for `AGENT_MODEL` and `OPENAI_*`
- [x] `.env.example` and the settings table in the docs list every variable

**Done when:** no code in `src/` reads `os.environ` directly, and a missing `PROBELAUF_DRAFTER_MODEL` gives one clear error.

## 3. Remove the gate, rework `compare`

The gate was built for CI; Probelauf is used locally. Before the property tests, because it changes the comparison's rules.

- [x] Remove `gate()`, `Decision`, `probelauf gate`, `GATE_NAMES`, the exit codes and `--format md`
- [x] `compare` refuses different benchmarks and draft runs with an error, and warns at the top when more than 10 % of the results are errors
- [x] At the top of the report: the change in pass rate (e.g. `93 % → 64 % (−29 pp)`), and every forbidden tool call
- [x] List the `noise` scenarios that got worse, so 3/3 → 1/3 is visible
- [x] `--format json` without a decision; the schema becomes `docs/public/schema/compare-report.json`
- [x] The invoicing `degraded` config, README, skill and CLAUDE.md no longer mention the gate

**Done when:** `probelauf gate` is gone, and `compare baseline@v2 degraded@v2` shows the pass rate change and the scenarios that got worse.

## 4. Inaction never passes

An agent that does nothing must fail every released scenario.

- [x] `Scenario.passes_inaction`: no `answer_facts`, and every `end_state` predicate already holds on the fixtures (also catches guards alone)
- [x] `validate` and `run` warn about such scenarios, `release` refuses them; they still load, so `init` works without an extractor
- [x] The drafter prompt asks for a fact like `declined: true` when nothing may change; the review file warns
- [x] Existing scenarios still load (all of them already have `answer_facts` or a real `end_state`)

**Done when:** `validate` warns about a scenario with only `state_unchanged: true`, and `release` refuses it with a message that says why.

## 5. Property-based tests

Test the rules the rest of Probelauf relies on with Hypothesis, next to the existing example tests.

- [ ] Hypothesis as a dev dependency, with a CI profile that runs a fixed number of examples
- [ ] `tests/strategies.py`: strategies for valid `Scenario`, `Snapshot` and `Result` objects
- [ ] Core: reading a written scenario gives the same scenario; the content hash ignores key order and defaults; dates in fixtures stay strings
- [ ] Project: results written and read are the same; invalid names are always rejected
- [ ] Running: `diff_snapshots(a, b)` is empty exactly when `a == b`; facts always match themselves, ignore list order and match within the tolerance only
- [ ] Comparing: a run compared with itself shows no change; swapping the runs turns broke into fixed and back; errors never change a class
- [ ] Drafting: the cut is never after the first negatively rated turn

**Done when:** each rule above has a property test, and all of them pass in CI.

## 6. Built-in trace format

A project whose export writes Probelauf's trace JSON needs no Python to draft.

- [ ] `[draft] traces_dir`: read every `*.json` in it as a `Trace`; setting both `traces_dir` and `adapters.traces` is a `ConfigError`
- [ ] Publish the format as `docs/public/schema/trace.json`, checked against the model by a test
- [ ] `probelauf init` sets up `traces_dir` with one example trace
- [ ] The invoicing example keeps its own `TraceSource`, as the example for other formats

**Done when:** a project created with `init` drafts from a JSON file without any trace code.

## 7. The whole loop with a real model

Shows that the core works. Uses the local model (`google/gemma-4-e4b` in LM Studio) for agent, extractor and drafter.

- [ ] `probelauf draft` on the invoicing chat logs; review the drafts, approve some, reject others with a reason
- [ ] `probelauf release v3`
- [ ] `probelauf run -c baseline -k 3` and `-c degraded -k 3` on v3
- [ ] `probelauf compare baseline@v3 degraded@v3` shows the regression; two baseline runs compared show no change beyond noise
- [ ] `show` and `compare` list tokens per attempt and their difference
- [ ] Fix what breaks along the way; note numbers (model, date, pass rates) in the invoicing README

**Done when:** all of the above ran in one go, and the commands are written down as the quickstart for step 9.

## 8. Second example, integrated by the skill

Shows that the adapters and the skill work for a system Probelauf wasn't shaped around.

- [ ] A small ticketing system in `examples/ticketing/`: an MCP server on SQLite with three or four tools and a simple agent, without Probelauf adapters
- [ ] Run the integration skill on it: it writes the adapters and `probelauf.toml`, then `validate` and `run` pass
- [ ] Fix what the skill gets wrong, in the skill
- [ ] A few scenarios and traces in the built-in format (step 6)

**Done when:** `probelauf run` works in `examples/ticketing/` with adapters the skill wrote.

## 9. Documentation

Describes the state after steps 1–8.

- [ ] Every page matches the code: no gate, the built-in trace format, the `state_unchanged` rule, errors per module
- [ ] A new page "Errors": every error class per module, what it means, typical causes
- [ ] The quickstart walks through the loop from step 7
- [ ] The landing page with the pitch
- [ ] `npm run build` passes (no dead links)

**Done when:** someone new can follow the quickstart without reading the code.

## 10. GitHub

- [ ] Create the repository and push `main`
- [ ] CI runs on pull requests
- [ ] The documentation site deploys to GitHub Pages on every push to `main`
- [ ] Trusted publishers for the `testpypi` and `pypi` environments
- [ ] `[project.urls]` in `pyproject.toml`; `DOCS_REPO_URL` for the site

**Done when:** a pull request shows the checks, and the documentation site is online.

## 11. Release 0.1.0

- [ ] Tag `v0.1.0`; the release workflow publishes to TestPyPI
- [ ] Install from TestPyPI in a clean environment and run `init`, `validate`, `run`
- [ ] Publish to PyPI

**Done when:** `pip install probelauf` works.

---

## Built so far

### Core: scenarios and adapters
`src/probelauf/core/`

- [x] Scenario model, YAML loading and validation, content hash
- [x] Conversation history before the turn under test, including its tool calls
- [x] Scenario origin (`source_traces`, `cut_turn`, `reference_calls`)
- [x] The `Environment` and `AgentUnderTest` protocols, `DraftingEnvironment` for drafting

### Project and storage
`src/probelauf/project/`

- [x] `.probelauf/` with `probelauf.toml`, agent configs, immutable releases pinned by hash, runs on disk
- [x] `probelauf init` with adapter templates
- [x] `validate_project()` as a library function, `config@benchmark` resolved in the store
- [x] Importing adapter factories leaves `sys.path` as it was

### Running and grading
`src/probelauf/running/`

- [x] The runner: k repeats, errors never count as agent failures
- [x] Hard checks: `state_unchanged`, `end_state`, `tools_forbidden`, `max_steps`
- [x] Fact extraction for `answer_facts`, on the shared `JsonCompleter`
- [x] Tokens, cost and duration per attempt
- [x] `run_scenarios` without a project

### Comparing
`src/probelauf/comparing/`

- [x] Classes per scenario (broke, fixed, stable, noise, missing), metrics including tokens and cost
- [x] Text and JSON reports; run summary and attempt view

### Drafting from traces
`src/probelauf/drafting/`, see [Drafting from traces](docs/concepts/12-drafting.md)

- [x] `Trace` and the `TraceSource` protocol; consent filtered at the source
- [x] Cut selection from per-turn and per-trace feedback
- [x] Scaffold without an LLM; the drafter proposes only what needs judgment
- [x] Ground truth by running the reference calls; validation run against the policy config
- [x] File-based review: `draft`, `drafts`, `approve`, `reject`
- [x] A pipeline test set of ten known traces in the invoicing example

### Package and release
`pyproject.toml`, `.github/workflows/`, `scripts/`

- [x] Complete public API; examples import only `from probelauf import ...`
- [x] One subpackage per stage, one `constants.py` each
- [x] Package metadata, API test, tests on every supported Python
- [x] Workflows for CI and release, distribution check

### Skills
`skills/`

- [x] Integration skill: writes the adapters and `probelauf.toml`, runs `validate`
