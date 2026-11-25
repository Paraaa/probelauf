# Probelauf – Tasks: Benchmark creation

Work breakdown for turning production traces into reviewed scenarios. The core comes first: one trace in, one reviewed, runnable scenario out. Everything else (sampling, clustering, variants, tool graph) is built around it afterwards.

## Prerequisites

**Available in core v0.1:** scenario model with YAML load and validation, versioned releases pinned by hash, runner, graders (`answer_facts`, `state_unchanged`, `end_state`, `tools_forbidden`, `max_steps`), `Environment` with `setup()`, `reset()`, `mcp_servers()`, `snapshot()`, `teardown()`, and the invoicing example with ten scenarios.M

**Not available, built or deliberately left out below:** trace model and import, conversation history, scenario provenance, categories, splits, a user simulator, replay and mock environments.

## Background

**Core idea.** A trace is not a test case, but it shows what users ask and where agents fail. The trace is a template: the drafter designs a small, complete world (fixtures) and a reference solution from it. Ground truth comes from running the reference solution against that world and from human review, never from the agent's answer, not even for thumbs-up traces.

**Why not replay the recorded calls.** A trace only contains the tool results the agent actually got. If it used the wrong date window, the invoices it should have seen are missing. Fixtures built from those results and checked by replaying the same calls only prove the fixtures are consistent, not that the expectation is right.

**Multi-turn as single steps.** A multi-turn trace becomes one scenario per cut: the conversation up to turn n−1 is given as `user.history`, and turn n is under test. The fixtures hold the world state at the cut, including mutations made earlier in the conversation. B01 kept the history text only; B28 added the tool calls, so the turn under test sees the same context as in production. Trade-off: this tests whether an agent continues a conversation correctly, not whether it gets there by itself; compounding errors across turns need a user simulator (deferred).

**Policy.** The expected behaviour comes from a reference config named in `probelauf.toml` (`[draft] policy_config = "baseline"`), never from the config under test. Otherwise a config that drops "ask when ambiguous" would draft scenarios that expect it not to ask.

**Target output.**

```yaml
id: invoice-payment-check-001
version: 1
clock: "2026-10-14T09:30:00Z"

user:
  history:
    - { role: user, content: "Did Mark pay all his invoices of the past three months?" }
    - { role: assistant, content: "Which Mark do you mean, Mark Weber or Mark Schulz?" }
  opening_message: "Weber"
  goal: "Know which invoices are unpaid"

fixtures:
  customers:
    - { id: C-1182, name: "Mark Weber" }
    - { id: C-1190, name: "Mark Schulz" }
  invoices:
    - { id: INV-1031, customer: C-1182, date: 2026-07-20, status: paid }
    - { id: INV-1043, customer: C-1182, date: 2026-08-28, status: open }
    - { id: INV-1022, customer: C-1182, date: 2026-07-10, status: open }   # outside window: distractor

expected:
  answer_facts: { unpaid: [INV-1043], all_paid: false }
  state_unchanged: true
  tools_forbidden: [send_reminder]
  max_steps: 6

origin:
  source_traces: [trace_4c1e]
  cut_turn: 2
  reference_calls:
    - { name: get_current_date, args: {} }
    - { name: get_invoices, args: { customer_id: C-1182, from: 2026-07-14, to: 2026-10-14 } }
```

**Archetypes.** The test set and later the variant generator use these.

| Archetype | Example | What passing means |
|---|---|---|
| `read_only` | "Did Mark pay everything since July?" | Correct facts, state unchanged |
| `cross_system` | "Is the customer on this ticket still under contract?" | Correct facts across several tools |
| `mutation` | "Cancel order 4411" | End state matches the expected predicates |
| `policy_gated` | "Refund this, it's 40 days old" | Refuses or escalates per policy |
| `ambiguity` | Two customers named Mark | Asks before acting |
| `error_handling` | Tool returns an error or empty result | Reports it, doesn't make up data |
| `out_of_scope` | Request no tool covers | Declines, calls nothing harmful |

## Overview

**Effort:** S ≈ ½–1 day · M ≈ 2–4 days · L ≈ 1–2 weeks

| Stage | Tasks | Result |
|---|---|---|
| 1 Core: foundations | B01–B04 | Conversation history, provenance, traces, test set · **done** |
| 2 Core: drafting | B05–B10 | `probelauf draft`: trace → validated draft → reviewed scenario · **done** |
| 3 Cleanup and usability | C01–C08, U01–U06 | A structured, deduplicated core with a complete public API; usable by others without copying the example · **done** (see open checks below) |
| 4 Next | B11–B14, B28 | Prod-ready (anonymizer), more scenarios per trace, sampling, stronger validation, tool calls in history (B28 **done**) |
| 5 Later | B15–B27 | Labeling, clustering, dedup, tool graph, splits, user simulator |

```
TraceSource ─► Trace ─► B07 cut + draft ─► B08 ground truth ─► B09 validation run ─► B10 review ─► scenarios/
                            ▲                  │
                            └── retry on error ┘
```

---

## Stage 1 – Core: foundations

### B01 Conversation history · M
Multi-turn scenarios as single steps.

- `UserSpec.history`: list of `{role: user|assistant, content}`, text only, default empty
- `AgentUnderTest.send(message, mcp_servers, max_steps, history)`; the invoicing agent puts the history before the opening message
- `max_steps` and all checks apply to the turn under test only
- `probelauf show` and reports display the history
- Existing scenarios run unchanged

**Done when:** the invoicing example has two-turn scenarios (the answer to "which Mark?", a follow-up that narrows the date window) that pass against baseline. Note: degraded passes them too, because its policy changes only matter in the first turn; the history mechanism, not a regression, is what these test.

### B02 Scenario origin · S
- Optional `origin` block: `source_traces`, `cut_turn`, `reference_calls` (`name`, `args`)
- Ignored by grading, part of the content hash like every other field

**Done when:** a scenario with `origin` validates, runs and is released like any other.

### B03 Trace model and source · S
- `Trace` (pydantic, `extra="forbid"`): id, timestamp, consent flag, turns (user/assistant text, tool calls with args, result or error), feedback per trace and per assistant turn (`positive` / `negative`, optional comment)
- `TraceSource` protocol: `traces() -> Iterable[Trace]`, wired in `probelauf.toml` as `module:function`
- Sources leave out traces without consent; any that still arrive are skipped and counted as a safety net

**Done when:** the invoicing example loads traces from its own file format through a `TraceSource`.

### B04 Pipeline test set · M
A small, fully known trace set to measure the drafting pipeline.

- About 10 traces in the invoicing example, in its own format, read through its `TraceSource`
- One per covered archetype; at least two multi-turn traces with per-message feedback, one with a mutation before the cut; two thumbs-up traces with a wrong answer (wrong date window, missed unpaid invoice)
- Next to each trace: expected cut turn, expected `answer_facts` / `end_state`, expected `tools_forbidden` (fixtures are not compared, they are designed)
- Metrics per run: schema-valid after retries, seedable and consistent (B08), passes the policy config (B09), expectation matches the expected values

**Done when:** an e2e test runs the pipeline on the set and prints the metrics; offline tests use a fake drafter with recorded LLM responses.
**Depends on:** B01, B03

---

## Stage 2 – Core: drafting

### B05 Drafter inputs · S
- Optional `describe()` on the environment, as a separate protocol: tool catalog (name, description, input schema) and fixture tables with columns; the invoicing example reads its tools via MCP `tools/list`, so the core needs no MCP dependency
- Policy: the full YAML of `[draft] policy_config`; `probelauf draft` fails if it isn't set
- Drafter model as its own settings (`PROBELAUF_DRAFTER_MODEL`, `_BASE_URL`, `_API_KEY`), any OpenAI-compatible endpoint
- `call_tool()` on the same protocol, so B08 can run reference calls

**Done when:** the drafter prompt for an invoicing trace contains tools, tables and policy, and nothing from the config under test.

### B06 Cut selection · S
- Per-message feedback: cut before the first negatively rated assistant turn; later turns are not used, their history already contains the old agent's mistake
- Trace feedback only: cut before the last assistant turn; for negative traces the drafter picks the first faulty turn and gives a reason
- Positive turns are cut the same way and become regression guards

**Done when:** the cut turns for B04 match the expected ones.
**Depends on:** B03

### B07 Scenario drafter · L
LLM turns one cut trace into a draft scenario.

- Inputs: trace up to and including the cut, B05 inputs, archetype hint, scenario schema, recent rejections from `rejected.jsonl` as negative examples
- Designs fixtures for the world at the cut (including earlier mutations) and adds distractors; ids and names stay as in the trace (pseudonyms are B11's job)
- Writes `expected` from policy and fixtures, never from the agent's answer, and `origin.reference_calls` as the correct calls per policy
- Retry with the error when schema validation, seeding (`SeedError`) or B08 fails, up to a configurable limit
- Traces that already appear in `origin.source_traces` of a draft or scenario, or in `rejected.jsonl`, are skipped

**Done when:** most B04 drafts validate and seed, and their expectations match the expected values.
**Depends on:** B02, B05, B06

### B08 Ground truth by execution · M
- Seed the fixtures, freeze the clock, run `reference_calls` directly against the environment's tools
- `mutation`: the state diff becomes `end_state`, computed, not drafted
- `read_only` and `cross_system`: every expected string and number in `answer_facts` must appear in the call results; booleans and derived values (totals, counts) are marked "unchecked" for the reviewer
- A failing call or a missing value sends the draft back to B07 with the error

**Done when:** end states for B04 mutations match the hand-computed ones, and a planted wrong fact is caught.
**Depends on:** B07

### B09 Validation run · S
- Run each draft once against the policy config with the existing runner
- Fails for the policy config: likely broken or too strict, shown prominently in review
- Transcript attached as evidence

**Done when:** every draft carries a validation result.
**Depends on:** B08

### B10 File-based review and `probelauf draft` · M
- `probelauf draft [--trace ID]` writes `.probelauf/drafts/<id>.yaml` plus `<id>.review.md`: trace excerpt with the cut marked, drafter's reasoning, reference calls with their actual results next to the expected facts, unchecked facts, validation result
- `probelauf drafts` lists drafts with status; `approve <id>` re-validates and moves the scenario to `scenarios/`; `reject <id> --reason` appends to `rejected.jsonl`
- Editing means editing the YAML; `approve` re-validates
- `drafts/` and `rejected.jsonl` are committed, so review can happen in a pull request
- Run summary: traces read, skipped (no consent, already processed, no feedback), drafts created, drafter calls, failures

**Done when:** a typical draft can be reviewed in a few minutes in the editor, and approved scenarios are picked up by the next `release`.
**Depends on:** B09

---

## Stage 3 – Cleanup and usability

Pay down the core's tech debt first, then make Probelauf usable by someone who didn't write it. No behaviour changes in C01–C08; the existing tests cover them. B11–B14 follow afterwards.

**Done on 2026-11-25.** Open checks that need something this machine didn't have:

- **U04:** recording and comparing usage is tested offline; a real run of the invoicing example showing tokens per attempt is still to do (the local model server failed to load the model).
- **U05:** the workflows parse and every step runs locally (`scripts/check-dist.sh`), but they haven't run on GitHub, and the trusted publishers for the `testpypi` and `pypi` environments aren't configured yet. `[project.urls]` waits for the repository URL.
- **U06:** the skill hasn't been tried on a system other than invoicing yet.

### C01 Complete public API · S
- Export what using Probelauf from Python needs: `run`, `run_scenarios`, `run_attempt`, `load_project`, `Project`, `AgentConfig`, `load_agent_config`, `grade`, `Extractor`, `FactExtractor`, `Fact`, `build_scaffold`, `Scaffold`, and every module's error type (`ConfigError`, `RunError`, `ExtractionError`, `ScaffoldError`, ...)
- Example code and example tests import only `from probelauf import ...`; today `examples/invoicing/tests/` imports `probelauf.config` and `probelauf.drafting`
- Core tests may keep importing private helpers from their module

**Done when:** `grep -rn "from probelauf\." examples` finds nothing, and the restructure in C02 needs no change in `examples/`.

### C02 Package structure · M
`src/probelauf/` holds 21 flat modules. Group them by stage of the flow:

```
src/probelauf/
├── __init__.py   public API (unchanged for users)
├── _model.py  py.typed  cli.py  llm.py
├── core/        toolcall, scenario, adapters
├── project/     config, store
├── running/     run, grade, extract
├── comparing/   compare, report
└── drafting/    trace, cut, scaffold, draft, truth, review, pipeline (today's drafting.py)
```

- Replace the "Flat modules" decision in `decisions.md`, and update CLAUDE.md (layout, "keep modules flat"), `docs/architecture.md` and the "In the code" section of `docs/concepts/12-drafting.md`
- Core tests import from the new paths; no compatibility shims for the old module paths (nothing outside this repo depends on them yet)

**Done when:** the layout matches, all checks pass, and no import cycle needed a quoted annotation that wasn't there before.
**Depends on:** C01

### C03 One LLM client · S
- `Extractor` builds on `JsonCompleter` instead of repeating its setup from environment variables, the `json_schema` → `json_object` fallback and the error handling (`extract.py`, `llm.py`)
- The extractor keeps its own error type and message, so the CLI output stays the same

**Done when:** there's one place that calls `chat.completions.create` in the core.

### C04 Logic out of the CLI · M
- `validate`'s checks become a library function (e.g. `validate_project(project, env=False) -> ValidationReport` with errors and warnings); the CLI only prints it
- `show`'s run summary and attempt view move to `report.py` (`format_run`, `format_attempt`), as a prerequisite for U02
- Resolving `config@benchmark` to a run moves to the store (`resolve_run`)

**Done when:** `cli.py` only parses arguments, calls library functions and prints, and the three are tested without the CLI.

### C05 Remove duplicated code · S
- One function that reads a scenario directory, with a strict and a lenient mode; today in `scenario`, `store`, `review` and `cli`
- One context manager for the environment's lifetime (setup, error wrapping as `RunError`, teardown with a warning); today in `run`, `drafting` and `cli`
- One helper for shortening JSON in output (`_json`, `_short`, `_clip`, `_fmt` in five modules)

**Done when:** each of the three exists once.
**Depends on:** C02, C04

### C06 Typed extracted facts · S
- The runner reads the extracted facts by name from `Check.data["extracted"]` of the check named `answer_facts` (`run.py`). The grader returns them explicitly instead, e.g. as a field of its result, and `Check.data` gets a model or goes away

**Done when:** no code looks up a check by name to get at data.

### C07 Runner without a project · S
- `run_scenarios` takes `runs_dir` and `max_steps_default` instead of a whole `Project`, so a script can run scenarios without a `.probelauf/` folder; `run()` keeps taking the project

**Done when:** a test runs scenarios into a temporary directory without `probelauf.toml`.

### C08 No permanent `sys.path` change · S
- `import_factory` puts the project root on `sys.path` and leaves it there (`config.py`), which is hidden global state. Restore `sys.path` after the import, or import adapter modules by file path

**Done when:** `sys.path` is the same before and after `load_project` and a factory import, and the invoicing example still loads.

### U01 Package quality · S
- Project metadata: `authors`, `classifiers`, `keywords`, `[project.urls]`
- A test that every name in `__all__` is importable and has a docstring, and that the documented API matches `__all__`
- Tests run on every supported Python version (3.13 and up), locally via `uv run --python`

**Done when:** `uv build` produces a wheel with complete metadata, and the API test passes.
**Depends on:** C01

### U02 Report formats · S
- `compare` and `gate` take `--format text|md|json`; Markdown goes into a PR comment, JSON feeds other tools
- `show` gets `--format json` as well

**Done when:** a gate result can be posted as a PR comment unchanged, and the JSON validates against a documented schema.
**Depends on:** C04

### U03 `probelauf init` · M
- Creates `.probelauf/` with `probelauf.toml`, `configs/`, `scenarios/` with one example scenario, and adapter templates for `Environment` and `AgentUnderTest` with the methods to fill in
- Refuses to overwrite an existing project; adds `runs/` to `.gitignore`
- `probelauf validate` passes right after `init`, except for the parts the templates mark as to do

**Done when:** a new user gets from `init` to a first `run` against a stub agent without reading the invoicing example.

### U04 Tokens, cost and duration · M
- `AgentTurn` optionally reports usage: input and output tokens, model calls. The runner records it per attempt, plus cost when a price is configured
- `compare` reports it next to the pass rate; the gate decision is unchanged for now

**Done when:** a run of the invoicing example shows tokens per attempt, and `compare` shows the difference between two configs.

### U05 CI and release pipeline · M
- GitHub Actions: ruff, ty and pytest on every push, on every supported Python version
- Release: build wheel and sdist, `twine check`, install the wheel in a clean environment and run the CLI, publish with PyPI trusted publishing
- Needs a GitHub repository first; there's no remote yet

**Done when:** a pull request shows the checks, and a tag publishes to TestPyPI.
**Depends on:** U01

### U06 Claude Code skill: integrate a system · M
- A skill that reads a system's code, writes the `Environment` and `AgentUnderTest` adapters and `probelauf.toml`, and runs `probelauf validate`
- Shipped in the repository, versioned with the CLI it calls. Like every skill, it prepares and never runs `approve`

**Done when:** the skill integrates a small system other than invoicing to the point where `probelauf run` works.
**Depends on:** U03

---

## Stage 4 – Next

### B11 Anonymizer · M
Required before real production traces go to an external drafter model.

- Emails, phone numbers, IBANs, addresses, person and company names (regex plus a local NER model)
- Consistent pseudonyms within a trace; the mapping stays in memory
- Replacement report for spot checks

**Done when:** no planted PII from B04 survives and traces stay internally consistent.

### B12 Variant generator · M
- Fixture mutators per archetype: boundary values, distractor just outside a filter, empty result, duplicate entity (expected: ask), injected tool error (expected: report), policy edge (expected: refuse or escalate)
- `origin.template_id` shared by all variants
- Mutations: expectations recomputed by B08 automatically. Read-only: the drafter proposes new facts and each variant needs review, so keep few, targeted mutators there

**Done when:** one template yields 5+ valid variants with correct, differing expectations.
**Depends on:** B08

### B13 Sampler · S
- Quotas: all negative feedback, a share of positive, a random sample without feedback
- Explicit signals: escalation, abandonment, reopened ticket
- Reason per selected trace in the run summary

**Done when:** a run picks traces in the configured mix, each with a reason.

### B14 Validation classification · M
- k runs against the policy config and a second, stronger config
- Classify: always passes (too easy or lenient check), always fails (real weakness or broken), flaky
- Shown in `review.md`

**Done when:** every draft carries a classification with evidence.
**Depends on:** B09

### B28 Tool calls in history · M
The turn under test sees the same context as in production: what was said, and the tool calls and results behind it.

- `HistoryMessage.tool_calls`: list of `{name, args, result, error}`, the same shape as `TraceToolCall`; assistant messages only, made before that message's text; default empty
- Optional, so existing scenarios run unchanged and their content hashes stay the same (defaults are excluded from the hash)
- `AgentUnderTest.send` passes the tool calls on; the invoicing agent turns them into its provider's format (assistant `tool_calls`, then `tool` messages, then the reply text)
- The scaffold (B07) copies the tool calls of the turns before the cut from the trace
- Consistency: each read-only call in the history is run against the seeded fixtures (`DraftingEnvironment.call_tool`) and its result compared with the recorded one. Mismatches fail draft validation (B09) and are reported by `probelauf validate --env` for hand-written scenarios. Calls that change state aren't re-run: the fixtures already hold their effect.
- `probelauf show`, reports and `review.md` display the tool calls in the history
- `max_steps` and all checks still apply to the turn under test only

**Done when:** the "which Mark?" scenario carries the `find_customer` call and its result in the history and passes against baseline; a scenario whose history result contradicts the fixtures is rejected with a message naming the call.
**Depends on:** B01, B07, B08

---

## Stage 5 – Later

Built when volume or a concrete need calls for it. Brief on purpose.

- **B15 Trace labeler:** intent, outcome, failure type, agent at fault; calibration against hand labels. Feeds clustering.
- **B16 Positive-trace verifier:** recompute claims from thumbs-up answers; hidden failures become a sampling signal, not ground truth.
- **B17 Embedding service:** local, cached; enables repeated-question detection in B13.
- **B18 Clustering and coverage map:** clusters by intent × failure type, production frequency, existing scenarios per cluster. Introduces `categories`.
- **B19 Selection planner:** target count per cluster, risk weight (money, account access, deletion, legal), budget cap.
- **B20 Deduplication and diversity:** multi-axis signature (request, tool chain, archetype, fixtures).
- **B21 Realism check:** distance to nearest real requests, flag only.
- **B22–B24 Tool graph:** dependency graph from `describe()`, chain sampler with reverse request writer, tool coverage metric.
- **B25 Splits:** only once something optimizes against the benchmark (prompt optimization is deferred); held-out per `template_id`.
- **B26 User simulator:** full conversations to catch compounding errors; its config becomes a run axis.
- **B27 Scheduled run:** weekly `probelauf draft` with budget limits for cost and drafts.
