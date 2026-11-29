# Decisions

Design decisions behind Probelauf core v0.1, and why. How things work is described in [concepts/](concepts/); this page records the choices that shaped them. Add new decisions here when you make them.

## Architecture

- **Two adapters, as protocols.** A system under test connects through `Environment` and `AgentUnderTest`, both `typing.Protocol`s. Implementers don't depend on a Probelauf base class.
- **Synchronous and sequential.** The core runs one attempt at a time on one environment instance. Parallel runs would need one environment per worker.
- **One subpackage per stage.** `src/probelauf/` groups its modules by stage of the flow: `core` (scenario, tool call, adapter protocols), `project` (config and store), `running`, `comparing` and `drafting`, with `llm`, `cli` and the model base at the top. It replaced 21 flat modules, where the core and the drafting pipeline were hard to tell apart. The public API is re-exported from `probelauf`, so the layout is free to change; subpackage `__init__.py` files stay empty to avoid import cycles. Built with Typer, pydantic, pytest and ruff.
- **Files only.** Scenarios and configs are YAML, benchmark manifests and run results are JSON. There's no database or server.
- **Typed package, checked strictly.** Probelauf ships `py.typed`, and ty checks `src`, `examples` and `tests`. Strict everywhere, not only in the core, so that tests and examples show how the typed API is meant to be used.
- **ty instead of pyright.** ty is much faster and comes from Astral, like uv and ruff, so it doesn't need Node. It has no strict mode, so the config gets close to one instead: warnings fail the check, `unsound-assignment` and `unsound-return` stop an `Any` from leaking into a typed value, and only `# ty: ignore[rule]` suppresses a diagnostic. An unused suppression is an error too. ty doesn't report every expression whose type is unknown, as pyright's strict mode did, and it's still pre-1.0, so the version is pinned in `uv.lock` and new releases may add diagnostics.
- **One model base.** Every pydantic model derives from `probelauf._model.Model`: unknown fields are rejected and instances are frozen. Nothing needed to be mutable. The base is private, so it isn't API to keep stable.
- **One `ToolCall` everywhere.** The agent's turn, the scenario history, traces and transcripts all use the same `ToolCall` model in its own module (`toolcall.py`, to avoid an import cycle between `adapters` and `scenario`). It replaced a dataclass and two identical models, `HistoryToolCall` and `TraceToolCall`. Content hashes stayed the same; a test pins one.
- **Models for structure, aliases for open JSON.** Records with a known shape are models (`Rejection`, `ChatMessage`), not dicts. Fixture rows, tool arguments and results are open JSON: the public API names them with aliases over `Any` (`Row`, `Fixtures`, `Snapshot`, `ToolArgs`), because `pydantic.JsonValue` there would reject implementers' more precise types (`dict` is invariant). Internally, code that walks JSON uses `JsonValue`.
- **ruff rules.** On top of the defaults: annotations, docstrings (Google), ruff's own rules, simplifications, comprehensions, performance and pytest style. Ignored on purpose: `ANN401` (`Any` at open JSON boundaries), `PERF401` (loops that append in a fixed order read better), `PT018` (`assert a and b` is fine in tests) and `RUF012` (a false positive on pydantic field defaults).

## Project and versioning

- **One `.probelauf/` folder.** Everything Probelauf owns lives in `.probelauf/` at the root of the system under test: `probelauf.toml`, `scenarios/`, `configs/` and `benchmarks/` (committed), and `runs/` (gitignored). It's found by searching upwards from the current directory, like git.
- **Wiring by name.** `probelauf.toml` references adapter factories as `module:function`. Agent configs are opaque YAML, passed to `make_agent(config)` as a dict.
- **Three independent axes.** Every run records the benchmark, the agent config (name and hash) and the environment version. `compare` requires the same benchmark and reports which of the other two changed.
- **The environment version covers only the code that runs.** Scenario, config and benchmark changes are separate axes, and tests and docs don't change behaviour, so none of them count as environment changes. In the invoicing example that's `src/` and `pyproject.toml`.
- **Immutable releases, pinned by hash.** A manifest lists `(id, version, sha256)` per scenario. Content changed without a version bump, or a bump without a new release, is an error. `released_against_environment` is informational and never enforced.
- **A version bump retires the old release.** Only the current version of each scenario is kept, so older benchmarks that pin it stop loading. A bumped scenario replaces an outdated standard, and results aren't comparable across benchmarks anyway, so archiving old versions would add complexity without saving a run. Git history keeps the old files.
- **Drafts don't block releases.** `load_benchmark` ignores scenario files that aren't in the release, including broken ones. Broken files are named only if a released scenario is missing.

## Running and grading

- **Errors never count as agent failures.** Result statuses are `pass`, `fail` and `error`. Errors are left out of comparisons; too many of them make a comparison invalid.
- **Steps are tool calls**, so the count doesn't depend on how an agent is built inside.
- **The environment decides what's volatile.** Snapshots leave out volatile fields in the adapter; the core has no diff-ignore rules.
- **Ground truth from data, not from an LLM.** Hard checks are plain code. The only LLM use is fact extraction, and it never sees the expected values: it gets field names and types, and code compares the result.
- **Extracted values are bare.** The extractor is told to give identifiers without labels or descriptions. Without that, a local model returned `"Invoice INV-1043"` and `"INV-1043 (899.00 EUR)"` for correct replies.
- **No silent skips.** A scenario with `answer_facts` but no extractor is an error. The extractor is only created when a scenario needs it.
- **Strict value comparison.** In checks, `1 == 1.0`, but a bool never equals a number (`True != 1`, unlike Python's `==`).
- **Readable, crash-safe results.** `results.json` is an indented array, rewritten atomically after each attempt, instead of JSON Lines.

## Comparing

- **Only consistent flips count.** A scenario is `broke` or `fixed` only if it passed or failed every repeat on both sides. Anything mixed is `noise`.
- **Gate exit codes:** `0` pass, `1` review, `2` block (a forbidden tool was called), `3` invalid. CLI errors in `gate` also exit `3`, so CI never reads a broken setup as "review". Replaced: the gate is removed before v1, see [Scope of v1](#scope-of-v1).
- **Only complete runs are baselines.** `config@benchmark` resolves to the newest run that finished without being interrupted.
- **Every failing attempt is findable.** The report lists each repeat that didn't pass, with its failed checks and the `probelauf show` command for its transcript.

## The invoicing example

- **Stack.** An `MCPServer` (official `mcp` SDK 2.x) on SQLite, served over streamable HTTP on localhost, and an agent using the OpenAI Chat Completions API with a configurable `base_url` and a hand-written MCP tool loop.
- **Environment control.** The server runs for the whole run and opens a database connection per tool call, so in-place resets are visible at once. The clock is a `_probelauf_clock` table, read by a `get_current_date` tool. Side effects go to an `outbox` table, whose JSON payload the adapter flattens into columns.
- **A last turn at the step limit.** When the agent hits `max_steps`, it gets one more model turn without tools, so a scenario solvable in exactly `max_steps` calls can still be answered.

## Benchmark creation

Decided on 2026-11-09 while planning drafting scenarios from traces; the tasks are in `TASKS.md`. The core of it is implemented, see [Drafting from traces](concepts/12-drafting.md).

- **Core first.** The first milestone is one trace in, one reviewed, runnable scenario out. Sampling, labeling, clustering, variants, dedup, realism, splits and the tool graph come afterwards.
- **Traces through a protocol.** `Trace` is a pydantic model; a `TraceSource` protocol, wired by name in `probelauf.toml`, converts the user's own format. Probelauf knows only `Trace`.
- **Consent is filtered at the source.** A `TraceSource` leaves out traces without the user's consent, ideally in its query, so their data is never processed. `Trace.consent` stays a required field and a safety net: traces that still arrive without consent are skipped and counted.
- **Multi-turn as single steps.** A scenario can carry `user.history` and tests the next turn; fixtures hold the world state at the cut. This keeps grading deterministic. It doesn't catch compounding errors across turns; a user simulator stays deferred.
- **The history includes tool calls** (decided 2026-11-15). The turn under test should see the same context as in production, including the tool results the agent already has. Text only was meant to keep scenarios independent of tool names, but they depend on them anyway (`tools_forbidden`, `end_state`). The cost is a second copy of the world: tool results in the history must match the fixtures, so calls are re-run against the seeded fixtures and compared, in drafting and with `validate --env`. Only calls after the last write in the history are compared, since earlier ones saw an older state; whether a tool writes comes from `describe()`, or from a state change if unknown. A result matches if it contains the recorded one (any list order, extra fields allowed), so a tool that adds a field doesn't break old scenarios.
- **Cut before the first mistake.** Later turns aren't used, because their history already contains the old agent's error.
- **The trace is a template, not the truth.** The drafter designs fixtures and a reference solution (`origin.reference_calls`). The calls recorded in the trace aren't replayed: they are only as good as the agent that made them, and their results lack whatever a correct agent would have looked at. Replaying them reproduces the agent's answer, right or wrong.
- **Ground truth by execution where possible.** For mutations, the state diff of the reference calls is the expected end state. For read-only scenarios, code only checks that expected values appear in the call results, and a human confirms the rest in review.
- **Policy from a named reference config.** The drafter reads the expected behaviour from `[draft] policy_config`, never from the config under test. Risk: changing that config changes the specification of future drafts. A separate policy file is the way out if that bites.
- **The environment describes itself and calls its tools.** Drafting needs a `DraftingEnvironment`: `describe()` for tools and fixture tables, `call_tool()` to run reference calls. The core stays free of an MCP dependency; the invoicing example uses its MCP client.
- **File-based review.** Drafts and their evidence are files in `.probelauf/drafts/`, approved with `probelauf approve`, rejected with a reason in `rejected.jsonl`. Processed traces are derived from `origin.source_traces` and `rejected.jsonl`, with no extra state.
- **No splits yet.** Held-out sets only matter once something optimizes against the benchmark.
- **Code first, the LLM only for judgment.** Clock, history, message under test and the fixtures visible in the trace are built mechanically (the scaffold); the model proposes only reference calls, answer facts, extra fixtures and guards. `tools_forbidden` and `max_steps` are derived. A first version let the model write the whole scenario; with a 4B local model nearly every draft failed on parts that never needed judgment (history shape, invented fields, renamed ids, missing `tools_forbidden`).
- **Fixtures from recorded results.** Rows come from objects in tool results that match a table's columns, last version wins. This keeps real ids and earlier changes, but puts production data into scenarios: with real traces, they must be anonymized before scenarios are committed (by the export, see [Scope of v1](#scope-of-v1)).
- **Positive changes need no model.** A positively rated turn that changed state uses its recorded calls as the reference solution; the model is asked only if they don't run on the scaffold.
- **Dates are given, not computed.** The prompt lists the usual relative dates from the clock; the 4B model repeatedly computed "three months ago" wrong.
- **Ids and names stay as in the trace.** The drafter doesn't invent pseudonyms; that's the export's job. It keeps ground-truth checks meaningful: expected facts must appear in the results of calls on the same ids.
- **Execution decides the state.** The expected state comes only from the diff of the reference calls (`derive_state`); predicates the drafter gives are guards that must hold.
- **Expected failures are explicit.** A reference call can carry `expect_error: true` (unknown id in an error-handling scenario); an unexpected failure, or an expected one that succeeds, sends the draft back. A draft may also have no reference calls at all, when the agent should call nothing.
- **Validation doesn't write runs.** Drafts are checked against the policy config with `run_attempt()`, so `baseline@draft` keeps meaning the newest real draft run.
- **Drafter settings are environment variables**, `PROBELAUF_DRAFTER_*`, like the extractor's: the endpoint is deployment, not project content.

## Documentation

- **VitePress for the site.** `docs/` is the VitePress source folder, with `docs/package.json` as its own small npm project so the Python root stays free of Node files. The Markdown files stay readable on GitHub: `concepts/README.md` is rewritten to `/concepts/`, and links to files outside `docs/` (source, examples) point to the repository if `DOCS_REPO_URL` is set, otherwise they render as plain text. The paper is excluded.
- **No API reference in v1.** VitePress doesn't understand the Sphinx roles in the docstrings, and a second tool (Sphinx or mkdocstrings) would have to be maintained for a package nobody uses as a library yet. The concept pages, an errors page and the published JSON schemas cover what users need. Idea kept in [ideas.md](ideas.md#api-reference).
- **Hosted on GitHub Pages**, deployed by a workflow on every push to `main`.

## Scope of v1

Decided on 2026-11-28 while planning what is left before the first release. The steps are in [TASKS.md](../TASKS.md); what was cut is in [ideas.md](ideas.md).

- **Goal.** A real release on GitHub, PyPI and a documentation site, built so it can later be used on a production agent. Development keeps working with example systems; no production system is modelled in the repository.
- **The core first.** v1 is done when the whole loop has run with a real model on the invoicing example: draft from traces, review, release, run two configs, compare. Variant generator, sampler, validation classification, splits, the user simulator and drafting at scale are out of v1.
- **No anonymizer in the core.** Traces are anonymized by the export that produces them. An optional module stays an idea, as does a pipeline object that chains the stages.
- **No gate.** An agent is developed and tested locally (`run`, `compare`, read the report) before it is pushed, so an exit code for CI would only repeat what the developer has already seen. `probelauf gate`, its exit codes, the Markdown format for PR comments and the decision in the JSON report are removed. `compare` instead shows the change in pass rate, forbidden tool calls and the `noise` scenarios that got worse, so partial regressions (3/3 → 1/3) are visible. Kept as an idea with its CI strategy.
- **Inaction never passes a benchmark.** A scenario that an agent doing nothing would pass (no `answer_facts`, and every `end_state` predicate already true on the fixtures) loads, but `validate` and `run` warn and `release` refuses it; it needs a fact such as `declined: true` or a change to make. Otherwise a "do nothing" agent passes every refusal scenario, as on τ-bench. A warning while writing rather than a load error, so a new project (`init`) works without a fact extractor; the refusal at release keeps such scenarios out of every benchmark.
- **Errors per module.** Every error derives from `ProbelaufError`; each subpackage defines its errors in `exceptions.py`, with finer classes where a cause can be told apart (reset, snapshot, agent, grading). A result records the error class next to the message. A crash of the agent is an `error`, not a `fail`: an adapter can't reliably tell a bug in the agent from a failing model server.
- **One error status.** `env_error` and `harness_error` are merged into `error`. Nothing treated them differently, and the error class (`ResetError`, `SnapshotError`, `AgentError`, `GradingError`) already says what raised, so a second status only repeated it. Results written with the old statuses no longer load.
- **A built-in trace format.** `[draft] traces_dir` reads Probelauf's own trace JSON, so a project whose export writes that format needs no Python. A custom `TraceSource` stays possible; setting both is an error. The format is published as a JSON schema.
- **Property-based tests with Hypothesis** for the rules the rest of Probelauf relies on (content hash, YAML round trip, store round trip, snapshot diff, fact comparison, classification, cut selection), next to the example tests.
- **Settings through pydantic-settings.** Model endpoints are read into one settings model per endpoint (prefix, `.env`, validation, the API key as a secret) instead of by hand from `os.environ` with `python-dotenv`. A missing or invalid setting is a `ConfigError` naming the variable.
- **`.env` is read, not exported.** Probelauf reads the nearest `.env` from the project root upwards for its own endpoints and no longer loads it into `os.environ`. The system under test reads its own settings, so nothing it depends on is set behind its back. An empty value counts as unset, so `.env.example` can list a variable without a value.
- **A local model is enough for development.** `google/gemma-4-e4b` in LM Studio serves agent, extractor and drafter during development; whether a larger model is needed is decided later.
- **A second example, integrated by the skill.** A small ticketing system is built without adapters, and the integration skill writes them. This tests the skill and shows the adapters aren't shaped around invoicing.
- **No pytest integration.** A `pytest-probelauf` plugin was considered and rejected: `--only` already selects scenarios like `pytest -k`; a comparison against a baseline isn't a pass/fail test (a scenario that already failed in the baseline isn't a regression); runs against a real model are slow and cost money, so they must not run on every `pytest` call, and pytest-xdist conflicts with the sequential core; and it would be a second interface to maintain. Revisit if users ask to write scenarios in code.

## Deferred

Not in core v0.1: CI integration, a multi-turn user simulator, parallel runs, mock and replay environments, environment version pinning, rubrics and soft scores, categories, and prompt optimization. More ideas are in [ideas.md](ideas.md).
