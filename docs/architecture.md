# Architecture

How the code in `src/probelauf/` is organised. For what the parts do, read the [concept pages](concepts/); for why they are built this way, see [Decisions](decisions.md).

## Modules

Everything lives in `src/probelauf/`, grouped into one subpackage per stage of the flow. The public API is re-exported from `probelauf`, so code that uses Probelauf never imports a subpackage. Each subpackage keeps its module-level constants (limits, file names, patterns, prompts) in its own `constants.py`, and its error classes in its own `exceptions.py`. Every error derives from `ProbelaufError` in `probelauf/exceptions.py`.

| Module | Role |
|---|---|
| `_model.py` | The private base of every pydantic model: unknown fields rejected, frozen |
| `_text.py` | Rendering values in messages, reports and prompts |
| `llm.py` | `JsonCompleter`, the client for models that answer in JSON |
| **`cli/`** | **The `probelauf` command; the only place that imports rich** |
| `cli/app.py` | The commands: each builds one output model and prints it, as JSON or rendered |
| `cli/render.py` | One rich view per output model |
| `cli/progress.py` | The lines and live progress bar of `run` and `draft`, from their events |
| `cli/console.py` | The stdout console for results and the stderr console for progress and errors |
| `cli/models.py` | Output models of `init`, `approve` and `reject` |
| `cli/constants.py` | Colours, symbols, the width without a terminal, report limits |
| **`core/`** | **Shapes every other part uses** |
| `core/toolcall.py` | `ToolCall`, the one shape of a tool call everywhere |
| `core/split.py` | The training and test set, computed from the scenario id |
| `core/scenario.py` | The scenario model, loading YAML, the content hash, whether doing nothing passes |
| `core/values.py` | Comparing JSON values the way grading does |
| `core/adapters.py` | The two protocols you implement, the optional ones for drafting (`DraftingEnvironment`, `FixtureBuilder`), plus `McpServer`, `AgentTurn`, `Snapshot` |
| `core/constants.py` | The scenario id pattern, the warning for scenarios that doing nothing passes |
| **`project/`** | **The `.probelauf/` folder on disk** |
| `project/config.py` | Finding and loading `.probelauf/probelauf.toml`, adapter factories, agent configs |
| `project/init.py` | `probelauf init`: a new `.probelauf/` from the templates, or a copy of a bundled example |
| `project/validate.py` | `probelauf validate`: checking a project without running it |
| `project/store.py` | Benchmarks and runs on disk |
| `project/settings.py` | Model endpoint settings from the environment and `.env` (pydantic-settings) |
| `project/constants.py` | Folder and file names, the default step budget, the `draft` benchmark name |
| `project/templates/` | The files `probelauf init` writes |
| `project/examples/` | Copies of `examples/invoicing` and `examples/ticketing` for `init --example`, kept in sync by `scripts/sync-examples.py` |
| **`running/`** | **Running scenarios and grading each attempt** |
| `running/run.py` | The runner: setup, then reset → send → snapshot → grade per repeat, then teardown |
| `running/events.py` | What a run reports while it works: `RunStarted`, `AttemptFinished`, `RunInterrupted`, `Notice` |
| `running/grade.py` | The hard checks and the snapshot diff |
| `running/extract.py` | Fact extraction for `answer_facts` |
| `running/constants.py` | The extractor prompt, number tolerances, diff limits |
| **`comparing/`** | **Comparing two runs** |
| `comparing/compare.py` | Comparing two runs: classes, metrics, forbidden calls, warnings |
| `comparing/reports.py` | The output models of `compare`, `run`, `runs` and `show`, and the functions that build them |
| `comparing/constants.py` | The error share limit and the compare report version |
| **`drafting/`** | **Drafting scenarios from traces**, see [Drafting from traces](concepts/12-drafting.md#in-the-code) |
| `drafting/trace.py` | Traces, the `TraceSource` protocol and `JsonTraceSource` for the built-in format |
| `drafting/cut.py` | Choosing the turn under test |
| `drafting/scaffold.py` | The mechanical part of a draft, built without the LLM |
| `drafting/draft.py` | Building the drafter prompt and the retry loop |
| `drafting/truth.py` | Ground truth by running the reference calls |
| `drafting/pipeline.py` | `draft_traces()`, from traces to validated drafts, and its `DraftRunSummary` |
| `drafting/events.py` | What drafting reports while it works, one event per step of a trace |
| `drafting/review.py` | Draft and review files, `approve()`, `reject()` |
| `drafting/constants.py` | The drafter system prompt, prompt and step limits, scaffold thresholds, review file names |
| **`optimizing/`** | **Optimizing the system prompt and tool descriptions**, see [Optimizing prompts](concepts/14-optimizing.md#in-the-code) |
| `optimizing/prompts.py` | `Prompts`, and reading and writing them in an agent config |
| `optimizing/evaluate.py` | `Evaluator`: runs prompts on one set in an environment set up once; the metric for any optimizer |
| `optimizing/optimizer.py` | The `Optimizer` protocol, the built-in `LlmOptimizer`, loading the project's optimizer |
| `optimizing/optimize.py` | The loop, the acceptance rule and `OptimizationReport` |
| `optimizing/events.py` | What an optimization reports while it works |
| `optimizing/constants.py` | The optimizer prompt, limits of what it's shown, file names |

## Flow

```
cli ──► config (project, adapters) ──► run ──► adapters (your code)
 ▲                                      │
 │                                      ├──► grade ──► extract
 │                                      ├──► store (results, transcripts)
 └──────────── events ──────────────────┘

cli ──► store (load runs) ──► compare ──► reports (output model) ──► cli: JSON or rich view

cli ──► pipeline ──► trace ──► cut ──► scaffold ──► draft (llm) ──► truth ──► review (drafts/)
           │                                                          │
           └──► run (validation against the policy config)            └──► adapters (call_tool)

cli ──► optimize ──► evaluator ──► run (training set) ──► store
           │            ▲
           └──► optimizer (llm) ── proposes prompts ──┘
           └──► evaluator ──► run (test set) ──► compare ──► report, configs/<out>.yaml
```

Every command ends the same way: its stage returns an output model (`CompareReport`, `RunReport`, `ProjectValidation`, …), and the CLI prints it as JSON (`-f json`) or renders it with rich. While `run` and `draft` work, they report events to a listener, which the CLI turns into progress lines and a live bar.

## What is deterministic and what isn't

| Part | Deterministic? |
|---|---|
| The agent | No. That's why every scenario runs k times. |
| The environment | Yes: reset, seeded fixtures, frozen clock, side effects captured in an outbox. |
| Hard checks (state, tools, steps) | Yes, plain code. |
| Fact extraction | An LLM reads the reply, at temperature 0, without seeing the expected values. Code does the comparison. |
| Compare | Yes, plain code over stored results. |
| Optimizer | No. An LLM proposes prompts; whether one is kept is decided by code over the runs. |
