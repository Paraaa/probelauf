# Probelauf – Tasks

The plan for v1: fourteen steps, each building on the ones before. `[ ]` is open, `[x]` is done. Why the plan looks like this is recorded in [decisions.md](docs/decisions.md#scope-of-v1); what was cut is in [docs/ideas.md](docs/ideas.md). What is already built is listed per module at the end.

**v1 is done when** the whole loop has run with a real model on the invoicing example (draft, review, release, run two configs, compare), a second example system was integrated by the skill, and Probelauf is released on PyPI with its documentation site, whose tutorial can be followed from `pip install` on.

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
| 9 | [Examples ship with the package](#9-examples-ship-with-the-package) | project, examples | M |
| 10 | [Documentation](#10-documentation) | docs | L |
| 11 | [Terminal output with rich](#11-terminal-output-with-rich) | cli, comparing, running, drafting | M |
| 12 | [GitHub](#12-github) | release | S |
| 13 | [Optimizing prompts](#13-optimizing-prompts) | optimizing, core, cli | L |
| 14 | [Release 0.1.0](#14-release-010) | release | S |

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

- [x] Hypothesis as a dev dependency, with a CI profile that runs a fixed number of examples
- [x] `tests/strategies.py`: strategies for valid `Scenario`, `Snapshot` and `Result` objects
- [x] Core: reading a written scenario gives the same scenario; the content hash ignores key order and defaults; dates in fixtures stay strings
- [x] Project: results written and read are the same; invalid names are always rejected
- [x] Running: `diff_snapshots(a, b)` is empty exactly when `a == b`; facts always match themselves, ignore list order and match within the tolerance only
- [x] Comparing: a run compared with itself shows no change; swapping the runs turns broke into fixed and back; errors never change a class
- [x] Drafting: the cut is never after the first negatively rated turn

**Done when:** each rule above has a property test, and all of them pass in CI.

## 6. Built-in trace format

A project whose export writes Probelauf's trace JSON needs no Python to draft.

- [x] `[draft] traces_dir`: read every `*.json` in it as a `Trace`; setting both `traces_dir` and `adapters.traces` is a `ConfigError`
- [x] Publish the format as `docs/public/schema/trace.json`, checked against the model by a test
- [x] `probelauf init` sets up `traces_dir` with one example trace
- [x] The invoicing example keeps its own `TraceSource`, as the example for other formats

**Done when:** a project created with `init` drafts from a JSON file without any trace code.

## 7. The whole loop with a real model

Shows that the core works. Uses the local model (`google/gemma-4-e4b` in LM Studio) for agent, extractor and drafter.

- [x] Slim the invoicing adapter to what the tutorial teaches: starting the server, waiting for it, its log and the code version move into the system's code (e.g. `start_in_background()`, started with `python -m`); the adapter keeps `reset`, `snapshot`, `mcp_servers`, `send`, `describe`, `call_tool` and the factories
- [x] `# region` markers in the adapter for the parts the tutorial imports
- [x] `probelauf draft` on the invoicing chat logs; review the drafts, approve some, reject others with a reason
- [x] `probelauf release v3`
- [x] `probelauf run -c baseline -k 3` and `-c degraded -k 3` on v3
- [x] `probelauf compare baseline@v3 degraded@v3` shows the regression; two baseline runs compared show no change beyond noise
- [x] `show` and `compare` list tokens per attempt and their difference
- [x] Fix what breaks along the way; note numbers (model, date, pass rates) in the invoicing README

**Done when:** all of the above ran in one go, and the commands are written down as the script for tutorial part 1 (step 10).

## 8. Second example, integrated by the skill

Shows that the adapters and the skill work for a system Probelauf wasn't shaped around.

- [x] A small ticketing system in `examples/ticketing/`: an MCP server on SQLite with three or four tools and a simple agent, without Probelauf adapters
- [x] Run the integration skill on it: it writes the adapters and `probelauf.toml`, then `validate` and `run` pass
- [x] Fix what the skill gets wrong, in the skill
- [x] A few scenarios and traces in the built-in format (step 6)
- [x] Draft from tool results that aren't table rows: `get_ticket` returns a nested view, from which the scaffold builds incomplete rows, so `probelauf draft` failed on the ticketing traces. Now the optional `FixtureBuilder.fixtures_from_calls(calls)` on the environment builds the rows (all calls at once, so it can join across them), with `guess_fixtures` as fallback; the skill writes it when the tools don't return plain rows

**Done when:** `probelauf run` works in `examples/ticketing/` with adapters the skill wrote, and the commands are written down as the script for tutorial part 2 (step 10).

## 9. Examples ship with the package

`pip install 'probelauf[examples]'` and `probelauf init --example invoicing` give a working system to learn on, without cloning the repository.

- [x] Extra `examples` with what the examples need beyond the core (today only `mcp`; `openai`, `pydantic-settings` and `pyyaml` are core dependencies)
- [x] A copy of each example's system code (no adapter, no `.probelauf/` content except the traces) under `src/probelauf/project/examples/<name>/`, written by `scripts/sync-examples.py`; a test fails if the copy differs from `examples/`
- [x] `probelauf init --example NAME` copies it next to an empty `.probelauf/`; without the extra installed it says to install it; an unknown name lists the known ones
- [x] `scripts/check-dist.sh`: install the wheel with `[examples]`, `init --example invoicing`, copy in the solution (adapter, `probelauf.toml`, scenarios, configs) from `examples/invoicing/` and run `validate --env`
- [x] The ticketing example in `scripts/sync-examples.py`

**Done when:** in an empty folder, the built wheel plus the tutorial's code makes a project that passes `validate --env`.

## 10. Documentation

Describes the state after steps 1–9.

- [x] Every page matches the code: no gate, the built-in trace format, the `state_unchanged` rule, errors per module
- [x] A new page "Errors": every error class per module, what it means, typical causes
- [x] Tutorial part 1 on invoicing (output and draft ids measured on 2026-12-08 by replaying it in a fresh folder), one page per chapter: setup, connect the system (adapter by hand), a first scenario by hand, repeats and noise, scenarios from traces, release a benchmark, check a change (the reader writes the degraded config), next steps
- [x] Tutorial part 2 on ticketing (output measured on 2026-12-09 by replaying it in a fresh folder): chapter 9 connects the helpdesk with the integration skill and checks what it wrote, chapter 10 adds `fixtures_from_calls`, drafts from its chats and reviews the drafts; ends with a pointer to "Integrating your own system"
- [x] Code in the tutorial is imported from the examples with VitePress snippets (`<<< …#region`), never copied; command output is pasted by hand as typical output, with model and date
- [x] Each tutorial page cites the papers behind what it shows in a "Sources" section; `docs/references.md` collects all sources (moved from `ideas.md`), each checked to exist and say what we cite it for
- [x] The quickstart stays short: "watch it catch a regression" on the shipped benchmark (it already uses `compare` since step 3); the full loop moves to the tutorial
- [x] Sidebar section "Tutorial"
- [x] The landing page with the pitch
- [x] `npm run build` passes (no dead links, no missing regions)

**Done when:** someone new can follow the tutorial without reading the code.

## 11. Terminal output with rich

The output was plain text from string formatters, tested line by line. Decided on 2026-12-09, see [decisions.md](docs/decisions.md#terminal-output).

- [x] One output model (pydantic) per command; `-f json` on every command that prints results; the rich view renders the same model
- [x] Remove the text formatters (`format_report`, `format_run`, `format_attempt`, `format_run_list`, …) from the public API
- [x] `run` and `draft` report events instead of strings; the CLI shows one line per attempt or trace and a live progress bar
- [x] `cli.py` rewritten: errors handled in one place, not a decorator per command; rich as a direct dependency
- [x] Colours with fixed meaning plus symbols; no colour and no live bar without a terminal; results on stdout, progress and errors on stderr
- [x] Tests check models and JSON; rendering gets smoke tests only
- [x] Docs: outputs re-measured by replaying parts 1 and 2 (replay folders kept in `.replays/`), every output shown as a coloured SVG of the terminal (decided 2026-12-09: framed text blocks render badly in the browser). part 1 and the concept examples measured on 2026-12-09, part 2 replayed the same day, the quickstart on 2026-12-10
- [x] VS Code uses the project's `.venv` and ty instead of Pylance

**Done when:** every command renders from its model, `-f json` works everywhere, and the documented output is real and current.

## 12. GitHub

- [x] Create the repository and push `main` (github.com/Paraaa/probelauf, 2026-12-10)
- [x] A `LICENSE` file with the Apache-2.0 text (`pyproject.toml` already says Apache-2.0), so GitHub shows it and the wheel carries it
- [x] CI runs on pull requests (PR #1); pushes run CI only on `main`, so a PR branch isn't checked twice
- [x] The documentation site deploys to GitHub Pages on every push to `main` (`docs.yml`; Pages source must be "GitHub Actions" in the repository settings)
- [ ] Trusted publishers for the `testpypi` and `pypi` environments
- [x] `[project.urls]` in `pyproject.toml`; `DOCS_REPO_URL` for the site
- [x] The README's logo as an absolute URL to the repository: PyPI shows the README and doesn't resolve the relative `docs/public/brand/` path
- [x] If the site is served under `/probelauf/`: set `base` in the VitePress config and prefix the favicon in `head` with it (the logo and hero image get the base automatically)

**Done when:** a pull request shows the checks, and the documentation site is online.

## 13. Optimizing prompts

Let an optimizer improve the system prompt and the tool descriptions against a benchmark, without fooling ourselves: a training set to learn from, a test set to judge on. Decided on 2026-12-13, see [decisions.md](docs/decisions.md#optimizing-prompts) and issue #3.

- [x] Training and test set computed from the scenario id (or its source trace), `[optimize] test_share`; `run --split`, recorded in `run.json`, never a `config@benchmark` baseline, not comparable across sets
- [x] `Prompts` read from and written to the agent config; tool descriptions as overrides, only where they differ from the server's
- [x] `Evaluator`: prompts on one set, the environment set up once; the metric for optimizers with their own loop
- [x] The `Optimizer` protocol and a factory in `[optimize] optimizer`
- [x] `LlmOptimizer`: reflects on the failed attempts of the training set, `PROBELAUF_OPTIMIZER_*`
- [x] `probelauf optimize`: rounds on the training set, kept if better and nothing broke, the best judged on the test set and written to `configs/<out>.yaml`; report, progress, Ctrl-C
- [x] `probelauf table`: several runs side by side, one column per config (pooled over its runs), one row per scenario
- [x] Property tests for the split and the config round trip; fakes and tests for the loop and the command
- [x] Concept page, CLI, project setup, errors, glossary, architecture
- [x] Tutorial part 3, chapter 10: optimize the degraded config of part 1 (output measured on 2026-12-13 on the replayed tutorial project)
- [x] One optimization with a real model on the invoicing example (`pytest -m e2e`, gemma-4-e4b, 2026-12-13)

**Done when:** `probelauf optimize` proposes a config for the invoicing example and the report shows how it does on the test set.

## 14. Release 0.1.0

- [ ] Play through the tutorial once locally, in an empty folder with the locally built wheel
- [ ] Tag `v0.1.0`; the release workflow publishes to TestPyPI
- [ ] Install from TestPyPI in a clean environment and run `init`, `validate`, `run`
- [ ] Publish to PyPI

**Done when:** `pip install probelauf` works.

## Claude Code as the model

Not part of v1. Let the user's own Claude Code serve the model roles, so setting up Probelauf needs no extra API key, endpoint or model: Probelauf calls the installed `claude` binary headless (`claude -p --json-schema ... --tools ""`), the loops stay in Probelauf and stay synchronous. Claude Code first; other providers later. Proposed on 2026-12-19.

- [x] Look up the terms once more before building: on 2026-12-19, `claude -p` with a subscription login draws from the plan's normal limits ([support article](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-plan)), and third-party tools must not route requests through plan credentials or intermediate them ([legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)). Probelauf only starts the user's unmodified binary and never touches credentials; the docs say "you can also use Claude Code", not "instead of an API key"
- [x] `ClaudeCodeCompleter` in `llm.py`: `complete(messages, schema)` by `claude -p` with `--system-prompt`, `--json-schema`, `--output-format json`, `--tools ""`, `--model`, in an empty temporary directory, so the model sees only the prompt (keeps "the optimizer never sees the test set" and "the extractor never sees expected values"); the model name is recorded like any other
- [x] Backend per role in the settings (`PROBELAUF_OPTIMIZER_BACKEND=claude-code`, `PROBELAUF_DRAFTER_*`, `PROBELAUF_EXTRACTOR_*`) plus the model to use; a default that is cheap on plan limits, not the largest model (`BackendEndpoint`, default `sonnet`)
- [x] Optimizer first (one call per round, easiest to test), then drafter, then extractor (one call per attempt, so latency and plan limits matter most); #10, #11, each tried once on the invoicing example
- [x] Errors: `claude` missing, not logged in, limit reached, reply not matching the schema → the role's existing error, and an `error`, never a `fail`
- [x] Tests with a fake `claude`; an e2e test marked `e2e`
- [x] `probelauf init --skills`: copy the skills into `.claude/skills/` of the project (skills are Markdown, so no `probelauf[skills]` extra); in an existing project it only copies, and updates, them
- [x] A review skill (`skills/probelauf-review`): Claude goes through the drafts with the person, explains each scenario and what it would check, points out doubtful expectations, edits a draft on request, and runs `approve` or `reject` once the person has decided ([decision](docs/decisions.md#benchmark-creation))
- [x] Quickstart and tutorial use Claude Code as the default setup for Probelauf's models; the OpenAI-compatible endpoint (LM Studio etc.) stays documented as the alternative, and the example agent keeps its Chat Completions server. The measured output stays gemma's, with a note
- [x] Concept pages, settings reference, decision in `decisions.md`
- [ ] Not now: an MCP server (`probelauf mcp`) for working interactively in a session; skills and the CLI cover it

**Done when:** a new user with only Claude Code installed can follow the quickstart, draft scenarios and optimize a config without configuring a model endpoint.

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

### Optimizing prompts
`src/probelauf/optimizing/`, see [Optimizing prompts](docs/concepts/14-optimizing.md)

- [x] Training and test set, `Prompts` in the agent config, `Evaluator`, `Optimizer` protocol, `LlmOptimizer`, `probelauf optimize`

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
