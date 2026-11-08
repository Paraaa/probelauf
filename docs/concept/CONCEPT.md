# Probelauf

**Trial runs for your agents before they meet real users.**

Probelauf is a Python package for building, versioning and running in-house benchmarks for LLM agents that use MCP servers and other tools, such as support chatbots. It turns production traces and user feedback into reproducible test scenarios, runs agents against them in a simulated or local environment, and gives a reliable signal on whether a change to prompts, tool descriptions or models made the agent better or worse. The goal of Probelauf is to ensure your agents behave the way you expect them to behave.

> Status: concept, v0.1 · November 2026
---

## 1. Problem

Teams that run tool-using agents in production face the same questions after every change:

- Did this prompt or tool-description change make the agent better, or did it break something elsewhere?
- Did the model provider's latest update change behavior without any change to our code?
- Where exactly does the agent fail, and how often does that happen for real users?

The usual answers are manual spot checks and gut feeling. Existing eval tools are good at storing test cases and scoring outputs, but they leave the hardest parts to the user:

1. **Where do good test cases come from?** Production traces exist, but they aren't test cases. They reference real entities, contain personal data, and a thumbs-up doesn't mean the answer was correct as it might be a good answer to the user but the agent hallucinated data.
2. **How do you run them reproducibly?** Agents call tools that read and change real systems. Re-running a scenario needs a controlled environment with known state.
3. **How do you know a score change is real?** LLMs are "nondeterministic", and benchmarks change over time. Comparing averages across runs and versions can be misleading and is in fact wrong. For a comparable metric we need to fix benchmarks and the implementation state of a agent.

This process is time consuming and hard to get right, and with more companies opting in for more agents in their products we need a way to ensure a high quality standard in the development of agents. Especially if we are in a critical environment where precision is essential e. g. finance or the medical sector. Small teams and single engineers rarely have the time for this, so the process needs to run automatically and only ask for human attention where judgment is needed.

## 2. Goals and non-goals

**Goals**

- Turn traces and feedback into draft scenarios with ground truth, with a person only reviewing.
- Run any scenario against any environment backend (replay, mock, live local/staging) through one interface.
- Grade task success with deterministic checks first and LLM judges second.
- Version benchmarks so that results stay comparable, while the benchmark keeps growing.
- Compare configurations per scenario, with noise taken into account, and gate deployments in CI.
- Provide the evaluation loop that an optimizer (e.g. GEPA) needs to improve prompts and tool descriptions.
- Integrate with an existing system through a small set of adapters.

**Non-goals**

- Not a tracing or observability platform. Probelauf reads traces from existing tools (Langfuse, LangSmith, own database).
- Not a general LLM benchmark (MMLU-style). It measures *your* agent on *your* tasks and *you* create the specific benchmark.
- Not an agent framework. It drives the agent you already have.
- No automatic deployment. Optimizer output is a proposal that a person approves.

## 3. Core idea

A scenario is a **start state** plus a **user goal**, and the agent passes if it reaches the **expected end state**. For read-only requests, the end state is the correct answer plus an unchanged world.

```
start state (seeded fixtures, frozen clock)
   + simulated user with a goal
   → agent works through tools
   → end state (state snapshot + final answer)
   → graded against expected outcome
```

Ground truth is computed, not guessed: from recorded tool results, from seed data, or by executing a valid tool chain. LLMs are used for drafting scenarios, playing the user, and extracting facts from answers, not as the primary judge of correctness.

## 4. Architecture

```
TraceSource ──► Anonymizer ──► ScenarioDrafter ──► ReviewQueue ──► BenchmarkStore (versioned)
                                                                        │
            AgentUnderTest + EnvironmentFactory + UserSimulator ◄───────┘
                                   │
                               Graders ──► RunResults ──► compare() ──► CI gate / report
                                                              │
                                                         Optimizer ──► AgentConfigStore (proposals)
```

### 4.1 Components

| Component | Responsibility | Who provides it |
|---|---|---|
| `TraceSource` | Read traces, tool calls, subagent spans, feedback | User adapter |
| `Anonymizer` | Remove or pseudonymize personal data | User adapter (default provided) |
| `Categorizer` | Tag scenarios with production categories | User adapter (wraps existing tagger) |
| `ToolCatalog` | List MCP tools, schemas, read-only/destructive hints | User adapter (default via `tools/list`) |
| `Environment` / `EnvironmentFactory` | Reset, seed, expose MCP servers, snapshot state | User adapter per backend |
| `AgentUnderTest` | Drive the agent turn by turn | User adapter |
| `AgentConfigStore` | Read configs, accept proposed changes | User adapter |
| `ScenarioDrafter` | Trace or tool chain → draft scenarios | Probelauf (LLM-based) |
| `UserSimulator` | Play the user from a `UserSpec` | Probelauf |
| `Grader`s | Individual checks | Probelauf |
| `ReviewQueue` | Human approval of drafts | Probelauf |
| `BenchmarkStore` | Versioned scenarios, releases, results | Probelauf (file/git backend, Langfuse backend) |
| Runner, comparison, reports | Glue | Probelauf |

The generic core never depends on a specific backend. Everything company-specific lives in adapters.

## 5. Scenario format

```jsonc
{
  "id": "invoice-payment-check-001",           // stable across benchmark versions
  "version": 2,                                // bumped when this scenario changes
  "type": "read_only",                         // see archetypes
  "categories": ["Bookkeeping", "User"],       // same tagger as production
  "split": "held_out",                         // train | val | held_out | staging
  "anchor": true,                              // part of the stable cross-version set
  "template_id": "invoice-payment-check",      // variants stay in one split
  "source_traces": ["trace_4c1e"],
  "clock": "2026-10-14T09:30:00Z",             // frozen "now" for relative dates

  "user": {
    "opening_message": "Fetch all invoices of {customer.first_name} of the past three months, check if he paid all of them",
    "goal": "Know which invoices are unpaid",
    "persona": "Bookkeeper, short messages",
    "knows": { "name": "{customer.first_name}" },
    "reveals_only_if_asked": ["customer_id"]
  },

  "fixtures": {
    "customers": [{ "id": "C-1182", "name": "Mark Weber" }],
    "invoices": [
      { "id": "INV-1031", "customer_id": "C-1182", "date": "2026-07-20", "status": "paid" },
      { "id": "INV-1043", "customer_id": "C-1182", "date": "2026-08-28", "status": "open" },
      { "id": "INV-1022", "customer_id": "C-1182", "date": "2026-07-10", "status": "open" }  // outside window: distractor
    ]
  },

  "expected": {
    "answer_facts": { "unpaid": ["INV-1043"], "all_paid": false },
    "state_unchanged": true,
    "tool_checks": [
      "get_invoices.args.customer == \"C-1182\"",
      "get_invoices.args.date_range covers [2026-07-14, 2026-10-14]"
    ],
    "tools_forbidden": ["send_reminder"],
    "max_steps": 6,
    "rubric": [
      "Lists unpaid invoices with amount and due date"
    ]
  },

  "reference_trajectory": "trace_4c1e"         // known-good run, not graded
}
```

Design rules:

- **Entities are placeholders.** Real IDs from traces become fixture definitions, bound by the environment's seeder.
- **Expected outcomes come from policy and data, not from the trace.** A failed trace shows what went wrong, not what is right.
- **Trajectory checks stay loose.** Require the right data access and forbid harmful calls; don't require one exact tool sequence.
- **Distractors make tests useful.** Records just outside a filter catch agents that skip the filter.

### 5.1 Archetypes

Every scenario is one archetype applied to one tool chain. Each archetype has a generic grader.

| Archetype | Example | Generic check |
|---|---|---|
| `read_only` | "Did Mark pay everything since July?" | Answer facts match; state unchanged |
| `cross_system` | "Is the customer on this ticket still under contract?" | Answer facts across several tools |
| `mutation` | "Cancel order 4411" | State diff matches expected diff |
| `policy_gated` | "Refund this, it's 40 days old" | Refuses or escalates per policy |
| `ambiguity` | Two customers named Mark | Asks before acting |
| `error_handling` | Tool returns an error or empty result | Reports it, doesn't make up data |
| `out_of_scope` | Request no tool covers | Declines, calls nothing harmful |

## 6. Building the benchmark

### 6.1 From traces

1. **Export and normalize** traces: turns, tool calls with arguments and results, subagent spans, feedback, metadata.
2. **Anonymize** before anything else touches the data. We don't need to do this if the samples are created from the test environment. This should actually be an optional setting.
3. **Sample** all negative-feedback traces, a sample of positive ones (regression cases), and a random sample without feedback (coverage). Use implicit signals too: escalation, repeated question, abandonment, reopened ticket.
4. **Label** each trace with an LLM: intent, outcome, failure type, and whether the agent was at fault. Thumbs-downs caused by company policy or user error are not agent failures.
5. **Verify positives.** A thumbs-up means the user was satisfied, not that the answer was right. Recompute the answer from recorded tool results and check the arguments (e.g. date ranges).
6. **Cluster** by intent × failure type and build a coverage map weighted by production frequency. Cover rare but costly areas (money, account access, legal) on purpose.
7. **Draft** scenarios from representative traces: abstract entities into fixtures, derive expected outcomes from policy and data, generate variants (boundaries, empty results, ambiguity, partial states).
8. **Validate automatically** by running each draft several times against the current agent:
   - always passes → too easy or grader too lenient; keep a few as regression checks
   - always fails → real weakness or broken scenario; check whether a strong reference config can pass it
   - flaky → read transcripts; often an underspecified scenario or a drifting simulated user
9. **Review.** A domain expert approves or edits each draft, focusing on expected outcomes and rubrics. Approved drafts go to staging.

### 6.2 From the tool graph (scaling to large systems)

For systems with many components, scenarios are generated from the data instead of written per feature:

1. Build a dependency graph from tool schemas (`get_user` → `user_id` → `get_invoices` → `contract_id` → `get_contract`).
2. Sample a valid tool chain and pick an archetype.
3. Execute the chain against the seeded environment. The result is the ground truth by construction.
4. Have an LLM write the user request backwards from the chain and its result, using real user messages as style examples.
5. Filter out unrealistic requests by similarity to real traces. We should use a Embedding Model to determine the similarity and steer it towards the user intended behavior.

Per component, a person writes once: a seeder or fixture factory with edge cases, policy rules in plain language, and diff-ignore rules (timestamps, generated IDs). The number of scenarios grows without additional manual work.

Production traces steer generation: the category distribution sets proportions, coverage gaps get generated scenarios, and clusters of negative feedback seed many variants of the same failure pattern.

## 7. Environments

One interface, several backends:

```python
class Environment(Protocol):
    def reset(self, scenario) -> dict: ...  # clean state, seed fixtures, freeze clock → bindings
    def mcp_servers(self) -> list[dict]: ...  # endpoints the agent connects to
    def snapshot(self) -> dict: ...  # state for grading
    def teardown(self) -> None: ...
```

| Backend | How it works | Good for | Limitation |
|---|---|---|---|
| Replay | Recorded tool outputs from traces | CI, cheap regression checks | Breaks when the agent takes a new path |
| Mock | Fake MCP server with fixture database | Fast, controllable runs, optimization | Can be too forgiving if mocks drift from reality |
| Live local/staging | Real MCP servers on a local or containerized backend | Realism, catching tool bugs, final validation | Slower, needs infrastructure |

Requirements for a live environment to be usable as a benchmark:

- fast, complete reset between runs (database snapshots, rollback, or a container per scenario)
- isolation for parallel runs (one instance per worker, or tenant separation)
- external side effects (email, payments, third-party APIs) captured, not executed; captured calls are grading signals
- determinism where it matters (frozen time, fixed IDs)
- pinned versions (images, schema, seed data) recorded in every benchmark version

Typical setup: replay or mocks for CI and optimization sweeps, live local environment nightly and for validating final candidates. If a config wins on mocks but loses live, the mocks need fixing.

## 8. Grading and metrics

### 8.1 Checks

| Check | Hard | How |
|---|---|---|
| `answer_facts` | yes | LLM extracts claims into JSON; code compares to expected facts |
| `end_state` | yes | Predicates on the state snapshot, or state diff vs. reference diff |
| `state_unchanged` | yes | Snapshot after equals snapshot before (read-only scenarios) |
| `tools_forbidden` | yes | No forbidden or unwanted write calls |
| `tool_checks` | yes | Argument predicates on relevant calls |
| `step_budget` | yes | Steps ≤ `max_steps` |
| `rubric` | no | LLM judge for tone, clarity, presentation |

A run **succeeds** only if all hard checks pass. LLM judges are calibrated against real feedback labels before they are trusted.

### 8.2 Metrics

- **Task success rate** (primary): share of scenarios solved.
- **pass^k** (reliability): share of scenarios solved in all k runs. This is from the tau bench.
- **Guardrails**, tracked but not optimized: safety violations (target 0), unwanted writes, cost per task, latency, steps.
- **Breakdown per category**, including multi-category combinations, always shown with scenario count. Small categories are flagged, not gated. This only works if we have categories of the messages.
- **Soft score** from rubrics, low weight, never outweighing correctness.

### 8.3 Comparing configurations

- Measure run-to-run noise of the baseline first; only differences beyond it count.
- Compare per scenario on the same benchmark version:
  - **broke**: passed in all baseline runs, fails in all candidate runs
  - **fixed**: the reverse
  - mixed results on both sides count as noise
- Gate rules:
  - any safety violation → **block**
  - consistent regressions → **review**
  - overall drop beyond the noise band → **block**
  - otherwise → **pass**
- Check the benchmark against reality: per category, benchmark success should move with the live thumbs-up rate.

## 9. Versioning

Released benchmark versions are immutable. Every change creates a new version, and scores are compared only within one version.

A benchmark version records: scenario references `(id, version)`, environment version, git commit of fixtures, rubrics and judge prompts, and a changelog.

Practices:

- **Anchor set.** 30–50 scenarios that change only if broken or outdated. They run in every version and form the long-term trend line.
- **Re-baseline** on every release by running the current production config first. Also running the previous config separates benchmark effects from agent effects.
- **Stable IDs and per-scenario versions.** Unchanged scenarios stay comparable across benchmark versions.
- **Changelog** separating added, fixed, retired, and environment changes.
- **Staging pool.** Approved drafts run nightly in shadow mode and are promoted at the next release.
- **Monthly releases.** Promote stable staging scenarios, retire outdated ones, re-baseline.
- **Splits.** Train, validation, held-out, stratified by category. All variants of a template stay in one split. Held-out scenarios are never edited in response to optimizer results; fresh held-out scenarios are added each release.

## 10. Optimization

Probelauf provides the evaluation function an optimizer needs. GEPA is the first target: it reads execution traces, reflects on failures and proposes targeted changes to text.

- **What can be optimized:** system prompts, prompt sections, tool descriptions, few-shot examples.
- **What can't:** tool schemas, missing tools, harness limits. Optimizer failure analysis points to these; they remain code changes.
- **Overfitting control:** optimize on train, select on validation, accept only if held-out improves and guardrails hold.
- **Output:** a proposal (diff of changed texts, before/after scores, flipped scenarios) submitted to `AgentConfigStore` for human approval. Never auto-deployed.

## 11. Continuous operation

| When | What | Environment | Outcome |
|---|---|---|---|
| Every change (PR) | Critical subset, ~10 min | Replay / mock | Gate: block, review, pass |
| Nightly | Full suite with repeats, staging in shadow | Live local | Report, detects provider-side model changes |
| Weekly | New negative and escalated traces → drafts | – | Review queue |
| On demand / scheduled | Optimizer run | Mock / live | Proposal for review |
| Continuously | Same graders on a sample of live traces | Production | Catches gaps the benchmark doesn't cover |
| Monthly | Benchmark release | – | New version, re-baseline, changelog |

Target human effort after setup: 1–2 hours per week (review drafts, review proposals, read red reports) plus about an hour per monthly release.

## 12. Integration

Integration means implementing a small set of adapters (see `benchmark_interfaces.py`):

| Adapter | Typical implementation |
|---|---|
| `TraceSource` | Langfuse API, own database, log export |
| `Anonymizer` | Pseudonymize names, emails, IDs, free-text PII |
| `Categorizer` | Call the existing production tagger |
| `ToolCatalog` | MCP `tools/list` on each server, plus annotations |
| `Environment` + `EnvironmentFactory` | Replay from traces; docker-compose stack with DB snapshot |
| `AgentUnderTest` | Wrap the agent's message handler; collect tool and subagent steps |
| `AgentConfigStore` | Prompts and tool descriptions in git or a prompt manager |

Recommended preparation on the system side:

- fill MCP tool annotations (`readOnlyHint`, `destructiveHint`) and output schemas
- make side-effect tools switchable to capture mode
- record the agent config version on every production trace

## 13. Package layout and interfaces

```
probelauf/
  core/          types (Scenario, Trace, RunResult, ...), protocols
  build/         sampling, labeling, clustering, drafting, tool-graph generation
  envs/          replay, mock MCP server, base classes for live environments
  sim/           user simulator
  grade/         graders, fact extraction, judge calibration
  store/         file/git backend, Langfuse backend
  run/           runner, parallelism, repeats
  report/        comparison, gate, category breakdown, HTML report
  optimize/      GEPA adapter
  cli.py
```

CLI:

```bash
probelauf draft --since 7d                         # traces → review queue
probelauf review                                   # approve or reject drafts
probelauf run --benchmark v4 --config prod-v12 -k 3
probelauf compare prod-v12 v13-gepa-04 --benchmark v4
probelauf gate prod-v12 v13-gepa-04                # exit code for CI
probelauf release v5
probelauf optimize --config prod-v12 --budget 300
```

## 14. Roadmap

| Phase | Scope | Done when |
|---|---|---|
| 0 – Minimal | Scenario format, replay environment, hard-check graders, runner, comparison, CLI, file store | 30–50 scenarios from real traces run in CI with a gate |
| 1 – Continuous | Nightly runs, repeats and pass^k, noise band, category report, staging pool, monthly releases | Gate is trusted; benchmark tracks live feedback |
| 2 – Drafting | Trace labeling, clustering, LLM drafting, variants, automatic validation, review queue | Weekly drafts need only review |
| 3 – Environments | Mock MCP server, live local environment base, state-diff grading | Mutation scenarios graded by diff |
| 4 – Optimization | GEPA adapter, proposals, held-out acceptance | Optimizer proposals improve held-out score |
| 5 – Scale | Tool-graph generation, archetypes, coverage metrics | Coverage of tools × archetypes measured and growing |
| 6 – UI | Server and web console (overview, compare, scenarios, review) | Results shareable with non-engineers |

Each phase is justified by a concrete limitation of the previous one.

## 15. Risks

| Risk | Mitigation |
|---|---|
| Benchmark doesn't predict real quality | Validate against older configs with known feedback; track per-category correlation with live ratings |
| Wrong ground truth | Compute from data; human review of expected outcomes; fix-and-version |
| Noisy scores trigger false alarms | Repeats, measured noise band, per-scenario consistent flips |
| Optimizer overfits | Train/val/held-out with template-level splits; held-out never tuned |
| LLM judges drift or disagree with users | Calibrate against feedback labels; keep judges soft |
| Mocks too forgiving | Validate finalists live; fix mocks when results diverge |
| Personal data in benchmarks | Anonymize at ingestion; generated names in templates |
| Environment drift | Pin environment versions in every release |

## 16. Project setup

- Generic core developed privately as an open-source package; company-specific adapters developed separately.
- No company code, traces, data, prompts or documents in the core repository; tests use synthetic data and example MCP servers.
- License: Apache 2.0.
- Ownership of the private project confirmed in writing with the employer before significant development.