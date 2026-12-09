# Architecture

How the code in `src/probelauf/` is organised. For what the parts do, read the [concept pages](concepts/); for why they are built this way, see [Decisions](decisions.md).

## Modules

Everything lives in `src/probelauf/`, grouped into one subpackage per stage of the flow. The public API is re-exported from `probelauf`, so code that uses Probelauf never imports a subpackage. Each subpackage keeps its module-level constants (limits, file names, patterns, prompts) in its own `constants.py`, and its error classes in its own `exceptions.py`. Every error derives from `ProbelaufError` in `probelauf/exceptions.py`.

| Module | Role |
|---|---|
| `_model.py` | The private base of every pydantic model: unknown fields rejected, frozen |
| `_text.py` | Rendering values in messages, reports and prompts |
| `llm.py` | `JsonCompleter`, the client for models that answer in JSON |
| `cli.py` | The `probelauf` command |
| **`core/`** | **Shapes every other part uses** |
| `core/toolcall.py` | `ToolCall`, the one shape of a tool call everywhere |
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
| `running/grade.py` | The hard checks and the snapshot diff |
| `running/extract.py` | Fact extraction for `answer_facts` |
| `running/constants.py` | The extractor prompt, number tolerances, diff limits |
| **`comparing/`** | **Comparing two runs** |
| `comparing/compare.py` | Comparing two runs: classes, metrics, forbidden calls, warnings |
| `comparing/report.py` | The text reports for `compare`, `runs` and `show` |
| `comparing/formats.py` | The JSON output: the `CompareReport` model, runs and attempts |
| `comparing/constants.py` | The error share limit, the compare report version, report limits |
| **`drafting/`** | **Drafting scenarios from traces**, see [Drafting from traces](concepts/12-drafting.md#in-the-code) |
| `drafting/trace.py` | Traces, the `TraceSource` protocol and `JsonTraceSource` for the built-in format |
| `drafting/cut.py` | Choosing the turn under test |
| `drafting/scaffold.py` | The mechanical part of a draft, built without the LLM |
| `drafting/draft.py` | Building the drafter prompt and the retry loop |
| `drafting/truth.py` | Ground truth by running the reference calls |
| `drafting/pipeline.py` | `draft_traces()`, from traces to validated drafts |
| `drafting/review.py` | Draft and review files, `approve()`, `reject()` |
| `drafting/constants.py` | The drafter system prompt, prompt and step limits, scaffold thresholds, review file names |

## Flow

```
cli ──► config (project, adapters) ──► run ──► adapters (your code)
                                        │
                                        ├──► grade ──► extract
                                        └──► store (results, transcripts)

cli ──► store (load runs) ──► compare ──► report

cli ──► pipeline ──► trace ──► cut ──► scaffold ──► draft (llm) ──► truth ──► review (drafts/)
           │                                                          │
           └──► run (validation against the policy config)            └──► adapters (call_tool)
```

## What is deterministic and what isn't

| Part | Deterministic? |
|---|---|
| The agent | No. That's why every scenario runs k times. |
| The environment | Yes: reset, seeded fixtures, frozen clock, side effects captured in an outbox. |
| Hard checks (state, tools, steps) | Yes, plain code. |
| Fact extraction | An LLM reads the reply, at temperature 0, without seeing the expected values. Code does the comparison. |
| Compare | Yes, plain code over stored results. |
