# Probelauf – Tasks

The plan, grouped by module. Each module lists what is built (one line each; details are in the [concept pages](docs/concepts/README.md) and the git history) and what is open, with what it takes and when it counts as done. `[ ]` is open, `[x]` is done. Ideas that aren't decided yet are in [docs/ideas.md](docs/ideas.md).

**Effort:** S ≈ ½–1 day · M ≈ 2–4 days · L ≈ 1–2 weeks

| Module | Status | Open next |
|---|---|---|
| [Core: scenarios and adapters](#core-scenarios-and-adapters) | done | – |
| [Project and storage](#project-and-storage) | done | later: splits |
| [Running and grading](#running-and-grading) | one check open | real run with tokens per attempt |
| [Comparing and gate](#comparing-and-gate) | done | – |
| [Drafting from traces](#drafting-from-traces) | core done, extensions open | anonymizer, variant generator, sampler, validation classification |
| [Package and release](#package-and-release) | open on GitHub | GitHub repository, CI run, trusted publishing |
| [Skills](#skills) | one check open | try the integration skill on another system |

---

## Core: scenarios and adapters

`src/probelauf/core/`: the scenario model, `ToolCall`, the adapter protocols.

- [x] **Conversation history** · M: `user.history` before the turn under test; `max_steps` and all checks apply to that turn only
- [x] **Tool calls in the history** · M: assistant messages carry their tool calls and results, so the turn under test sees the production context; existing content hashes stay the same
- [x] **Scenario origin** · S: optional `origin` block (`source_traces`, `cut_turn`, `reference_calls`), ignored by grading, part of the hash

## Project and storage

`src/probelauf/project/`: `.probelauf/`, `probelauf.toml`, agent configs, benchmarks and runs on disk.

- [x] **`probelauf init`** · M: creates `.probelauf/` with config, an example scenario and adapter templates; `validate` and `run` work right away
- [x] **Validation as a library function** · M: `validate_project()` returns errors and warnings, the CLI only prints them; `config@benchmark` resolves in the store
- [x] **No permanent `sys.path` change** · S: importing adapter factories leaves `sys.path` as it was

**Later**

- **Splits:** held-out scenarios per `template_id`, once something optimizes against the benchmark (prompt optimization isn't planned yet).

## Running and grading

`src/probelauf/running/`: the runner, the hard checks, fact extraction.

- [x] **One LLM client** · S: the fact extractor builds on `JsonCompleter`; one place calls `chat.completions.create`
- [x] **Typed extracted facts** · S: the grader returns the extracted facts explicitly instead of hiding them in `Check.data`
- [x] **Runner without a project** · S: `run_scenarios` takes `runs_dir` and `max_steps_default`, so a script runs scenarios without `.probelauf/`
- [x] **Tokens, cost and duration** · M: `AgentTurn` reports usage, the runner records it per attempt, plus cost when a price is set
- [ ] **Real run with tokens per attempt** · S: recording is tested offline only, the local model server failed to load the model
  - Start LM Studio with `google/gemma-4-e4b`, then in `examples/invoicing` run `probelauf run -c baseline` and `-c degraded`
  - **Done when:** `probelauf show` lists tokens per attempt, and `probelauf compare` shows the difference between the two configs

**Later**

- **User simulator:** whole conversations instead of single turns, to catch errors that compound over several turns; its config becomes a run axis.

## Comparing and gate

`src/probelauf/comparing/`: comparing two runs, the gate, reports.

- [x] **Report formats** · S: `compare`, `gate` and `show` take `--format text|md|json`; JSON follows the published `gate-report.json` schema
- [x] **Usage in the comparison** · M: `compare` shows tokens and cost next to the pass rate; the gate decision ignores them for now
- [x] **Reports out of the CLI** · S: run summary and attempt view live in `report.py`

## Drafting from traces

`src/probelauf/drafting/`: from production traces to reviewed scenarios. How it works: [Drafting from traces](docs/concepts/12-drafting.md).

```
TraceSource ─► Trace ─► cut + draft ─► ground truth ─► validation run ─► review ─► scenarios/
                            ▲              │
                            └ retry on error┘
```

- [x] **Trace model and source** · S: `Trace` and the `TraceSource` protocol, wired in `probelauf.toml`; traces without consent are skipped
- [x] **Pipeline test set** · M: about ten known traces in the invoicing example with expected cut, facts and end state, to measure the pipeline
- [x] **Drafter inputs** · S: tools and tables from `describe()`, the policy from `[draft] policy_config`, its own model settings
- [x] **Cut selection** · S: cut before the first negatively rated turn; positive turns become regression guards
- [x] **Scenario drafter** · L: the LLM proposes reference calls, facts and extra fixtures; retries with the error
- [x] **Ground truth by execution** · M: reference calls run against the seeded fixtures; the end state is computed, facts must appear in the results
- [x] **Validation run** · S: each draft runs once against the policy config; the transcript is evidence for review
- [x] **File-based review and `probelauf draft`** · M: `drafts/` with `<id>.review.md`, `approve`, `reject --reason`, run summary

### [ ] Anonymizer · M
Required before real production traces go to an external drafter model.

- Emails, phone numbers, IBANs, addresses, person and company names (regex plus a local NER model)
- Consistent pseudonyms within a trace; the mapping stays in memory
- Replacement report for spot checks

**Done when:** no PII planted in the pipeline test set survives, and traces stay internally consistent.

### [ ] Variant generator · M
More scenarios per trace.

- Fixture mutators per archetype: boundary values, distractor just outside a filter, empty result, duplicate entity (expected: ask), injected tool error (expected: report), policy edge (expected: refuse or escalate)
- `origin.template_id` shared by all variants
- Mutations: ground truth by execution recomputes the expectation. Read-only: the drafter proposes new facts and each variant needs review, so keep few, targeted mutators there

**Done when:** one template yields 5+ valid variants with correct, differing expectations.

### [ ] Sampler · S
Which traces get drafted.

- Quotas: all negative feedback, a share of positive, a random sample without feedback
- Explicit signals: escalation, abandonment, reopened ticket
- Reason per selected trace in the run summary

**Done when:** a run picks traces in the configured mix, each with a reason.

### [ ] Validation classification · M
How trustworthy a draft is.

- k runs against the policy config and a second, stronger config
- Classify: always passes (too easy or a lenient check), always fails (real weakness or broken), flaky
- Shown in `review.md`

**Done when:** every draft carries a classification with evidence.

**Later** (built when volume or a concrete need calls for it)

- **Trace labeler:** intent, outcome, failure type, agent at fault; calibrated against hand labels. Feeds clustering.
- **Positive-trace verifier:** recompute claims from thumbs-up answers; hidden failures become a sampling signal, not ground truth.
- **Embedding service:** local, cached; enables repeated-question detection in the sampler.
- **Clustering and coverage map:** clusters by intent × failure type, production frequency, existing scenarios per cluster. Introduces `categories`.
- **Selection planner:** target count per cluster, risk weight (money, account access, deletion, legal), budget cap.
- **Deduplication and diversity:** multi-axis signature (request, tool chain, archetype, fixtures).
- **Realism check:** distance to the nearest real requests, flag only.
- **Tool graph:** dependency graph from `describe()`, chain sampler with a reverse request writer, tool coverage metric.
- **Scheduled drafting:** weekly `probelauf draft` with budget limits for cost and drafts.

## Package and release

`pyproject.toml`, `src/probelauf/__init__.py`, `.github/workflows/`, `scripts/`.

- [x] **Complete public API** · S: everything needed from Python is exported; examples import only `from probelauf import ...`
- [x] **Package structure** · M: one subpackage per stage, one `constants.py` each
- [x] **Duplicated code removed** · S: one scenario directory reader, one environment lifetime manager, one JSON shortening helper
- [x] **Package quality** · S: metadata, a test that `__all__` is importable and documented, tests on every supported Python
- [x] **Workflows for CI and release** · M: ruff, ty, pytest, the distribution check and the docs build; release by tag through TestPyPI and PyPI
- [ ] **CI and release on GitHub** · S: the workflows run locally (`scripts/check-dist.sh`) but never ran on GitHub
  - Create the GitHub repository and push `main`
  - Configure trusted publishers for the `testpypi` and `pypi` environments
  - Add `[project.urls]` to `pyproject.toml`
  - **Done when:** a pull request shows the checks, and a tag publishes to TestPyPI

## Skills

`skills/`: Claude Code skills for Probelauf users, versioned with the CLI.

- [x] **Integration skill** · M: reads a system's code, writes the adapters and `probelauf.toml`, runs `probelauf validate`; never runs `approve`
- [ ] **Try the skill on another system** · M: so far only tried on invoicing
  - Pick or build a small system (own MCP server and agent)
  - **Done when:** the skill integrates it to the point where `probelauf run` works

---

## Background

**Core idea.** A trace is not a test case, but it shows what users ask and where agents fail. The trace is a template: the drafter designs a small, complete world (fixtures) and a reference solution from it. Ground truth comes from running the reference solution against that world and from human review, never from the agent's answer, not even for thumbs-up traces.

**Why not replay the recorded calls.** A trace only contains the tool results the agent actually got. If it used the wrong date window, the invoices it should have seen are missing. Fixtures built from those results and checked by replaying the same calls only prove the fixtures are consistent, not that the expectation is right.

**Multi-turn as single steps.** A multi-turn trace becomes one scenario per cut: the conversation up to turn n−1 is given as `user.history`, and turn n is under test. The fixtures hold the world state at the cut, including mutations made earlier in the conversation. The history carries the tool calls as well, so the turn under test sees the same context as in production. Trade-off: this tests whether an agent continues a conversation correctly, not whether it gets there by itself; compounding errors across turns need the user simulator (later).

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

**Archetypes.** The pipeline test set and the variant generator use these.

| Archetype | Example | What passing means |
|---|---|---|
| `read_only` | "Did Mark pay everything since July?" | Correct facts, state unchanged |
| `cross_system` | "Is the customer on this ticket still under contract?" | Correct facts across several tools |
| `mutation` | "Cancel order 4411" | End state matches the expected predicates |
| `policy_gated` | "Refund this, it's 40 days old" | Refuses or escalates per policy |
| `ambiguity` | Two customers named Mark | Asks before acting |
| `error_handling` | Tool returns an error or empty result | Reports it, doesn't make up data |
| `out_of_scope` | Request no tool covers | Declines, calls nothing harmful |
