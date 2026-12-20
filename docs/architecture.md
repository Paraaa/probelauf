# Architecture

How the code in `src/probelauf/` is organised, part of [Extending Probelauf](extending.md). For what the parts do, read the [concept pages](concepts/). For why they are built this way, see [Decisions](decisions.md).

## Modules

Everything lives in `src/probelauf/`, grouped into one subpackage per stage of the flow. The public API is re-exported from `probelauf`, so code that uses Probelauf never imports a subpackage. Each subpackage keeps its module-level constants (limits, file names, patterns, prompts) in its own `constants.py`, and its error classes in its own `exceptions.py`. Every error derives from `ProbelaufError` in `probelauf/exceptions.py`.

```mermaid
flowchart TB
  cli["<b>cli</b><br/>the probelauf command"]
  subgraph stages ["one package per stage"]
    direction LR
    drafting["<b>drafting</b><br/>traces to drafts"]
    running["<b>running</b><br/>run, check, extract"]
    comparing["<b>comparing</b><br/>compare, reports"]
    optimizing["<b>optimizing</b><br/>better prompts"]
    drafting ~~~ running ~~~ comparing ~~~ optimizing
  end
  subgraph base ["shared by every stage"]
    direction LR
    project["<b>project</b><br/>.probelauf/ on disk"]
    core["<b>core</b><br/>scenario, adapters, tool calls"]
    llm["<b>llm</b><br/>Claude Code or an endpoint"]
    project ~~~ core ~~~ llm
  end
  adapters["<b>your adapters</b><br/>environment and agent"]
  cli --> stages
  stages --> base
  base -.->|"imported by name"| adapters
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class cli,running,comparing,drafting,optimizing,project,core probe
  class llm part
  class adapters yours
```

Arrows point to what a layer uses. Within the stages, `optimizing` builds on `running` and `comparing`, and `drafting` on `running`. Every package raises errors from its own `exceptions.py`.

| Module | Role |
|---|---|
| `_model.py` | The private base of every pydantic model: unknown fields rejected, frozen |
| `_text.py` | Rendering values in messages, reports and prompts |
| `llm.py` | `JsonCompleter` for OpenAI-compatible endpoints and `ClaudeCodeCompleter` for the user's Claude Code, the clients for models that answer in JSON |
| **`cli/`** | **The `probelauf` command. The only place that imports rich** |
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
| `project/settings.py` | The models of extractor, drafter and optimizer from `[models]`, and API keys from the environment or `.env` |
| `project/constants.py` | Folder and file names, the default step budget, the `draft` benchmark name |
| `project/templates/` | The files `probelauf init` writes |
| `project/examples/` | Copies of `examples/invoicing` and `examples/ticketing` for `init --example`, kept in sync by `scripts/sync-examples.py` |
| `project/skills/` | Copies of `skills/` for `init --skills`, kept in sync by the same script |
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
| **`drafting/`** | **Drafting scenarios from traces**, see [the drafting code](#drafting-from-traces) |
| `drafting/trace.py` | Traces, the `TraceSource` protocol and `JsonTraceSource` for the built-in format |
| `drafting/cut.py` | Choosing the turn under test |
| `drafting/scaffold.py` | The mechanical part of a draft, built without the LLM |
| `drafting/draft.py` | Building the drafter prompt and the retry loop |
| `drafting/truth.py` | Ground truth by running the reference calls |
| `drafting/pipeline.py` | `draft_traces()`, from traces to validated drafts, and its `DraftRunSummary` |
| `drafting/events.py` | What drafting reports while it works, one event per step of a trace |
| `drafting/review.py` | Draft and review files, `approve()`, `reject()` |
| `drafting/constants.py` | The drafter system prompt, prompt and step limits, scaffold thresholds, review file names |
| **`optimizing/`** | **Optimizing the system prompt and tool descriptions**, see [Optimizing prompts](#optimizing-prompts) |
| `optimizing/prompts.py` | `Prompts`, and reading and writing them in an agent config |
| `optimizing/evaluate.py` | `Evaluator`: runs prompts on one set in an environment set up once. The metric for any optimizer |
| `optimizing/optimizer.py` | The `Optimizer` protocol, the built-in `LlmOptimizer`, loading the project's optimizer |
| `optimizing/optimize.py` | The loop, the acceptance rule and `OptimizationReport` |
| `optimizing/events.py` | What an optimization reports while it works |
| `optimizing/constants.py` | The optimizer prompt, limits of what it's shown, file names |

## Flow

### `probelauf run`

```mermaid
sequenceDiagram
  participant CLI as probelauf run
  participant Run as running/run.py
  participant Env as your environment
  participant Agent as your agent
  participant Check as running/grade.py
  participant Store as project/store.py
  CLI->>Run: run(project, config, benchmark, k)
  Run->>Env: setup()
  loop every scenario, k times
    Run->>Env: reset(scenario)
    Run->>Env: snapshot(), before
    Run->>Agent: send(message, mcp_servers, max_steps, history)
    Agent-->>Run: reply and tool calls
    Run->>Env: snapshot(), after
    Run->>Check: the checks, the extractor for answer_facts
    Check-->>Run: pass, fail or error
    Run->>Store: result and transcript
    Run-->>CLI: AttemptFinished
  end
  Run->>Env: teardown()
```

### `probelauf compare`

```mermaid
flowchart LR
  store["<b>project/store.py</b><br/>two stored runs"]
  compare["<b>comparing/compare.py</b><br/>broke, fixed, noise"]
  report["<b>comparing/reports.py</b><br/>CompareReport"]
  cli["<b>cli</b><br/>JSON or a rich view"]
  store --> compare --> report --> cli
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class store,compare,report,cli probe
```

### `probelauf draft`

```mermaid
flowchart TB
  subgraph first ["from the trace"]
    direction LR
    traces["<b>trace source</b><br/>your conversations"]
    scaffold["<b>cut and scaffold</b><br/>the turn to test, built from the trace"]
    drafter["<b>drafter</b><br/>proposes reference calls"]
    traces --> scaffold --> drafter
  end
  subgraph second ["to a draft"]
    direction LR
    truth["<b>truth</b><br/>runs the calls on your system"]
    validate["<b>validation run</b><br/>with the policy config"]
    review["<b>drafts/</b><br/>waits for your review"]
    truth --> validate --> review
  end
  first --> second
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class scaffold,truth,validate,review probe
  class drafter part
  class traces yours
```

### `probelauf optimize`

```mermaid
flowchart LR
  config["<b>agent config</b>"]
  evaluator["<b>Evaluator</b><br/>runs on the training set"]
  optimizer["<b>optimizer</b><br/>proposes new prompts"]
  test["<b>test set</b><br/>best prompt and start config"]
  out["<b>configs/&lt;out&gt;.yaml</b><br/>and the report"]
  config --> evaluator
  evaluator --> optimizer
  optimizer -->|"next round"| evaluator
  evaluator -->|"after the last round"| test --> out
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class evaluator,test,out probe
  class optimizer part
  class config yours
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
| Optimizer | No. An LLM proposes prompts. Whether one is kept is decided by code over the runs. |

## The code behind each page

The concept pages explain what Probelauf does. This section says where it happens in the code.

### Scenario

Page: [Scenario](concepts/02-scenario.md).

[`core/scenario.py`](../src/probelauf/core/scenario.py) defines the model (`Scenario`, `UserSpec`, `Expected`, `StatePredicate`) with pydantic and loads YAML files.

### Checks

Page: [Checks](concepts/05-checks.md).

- [`running/grade.py`](../src/probelauf/running/grade.py): `grade()`, one function per hard check, `diff_snapshots()`. `values_equal()` is in [`core/values.py`](../src/probelauf/core/values.py). `Scenario.passes_inaction` and `StatePredicate.holds()` in [`core/scenario.py`](../src/probelauf/core/scenario.py)
- [`running/extract.py`](../src/probelauf/running/extract.py): `Extractor`, `build_schema()`, `build_prompt()`, `compare_facts()`

### Run

Page: [Run](concepts/06-run.md).

- [`running/run.py`](../src/probelauf/running/run.py): `run()` loads the config and scenarios and builds the adapters. `run_scenarios()` is the loop, taking ready-made adapters and a `runs_dir`, so it also works without a project
- [`project/store.py`](../src/probelauf/project/store.py): `RunWriter`, `load_run()`, `load_transcript()`, `list_runs()`, `latest_run()`, and the `RunInfo`, `Result`, `Check` and `Transcript` models

### Benchmarks and versioning

Page: [Benchmarks and versioning](concepts/07-benchmarks.md).

[`project/store.py`](../src/probelauf/project/store.py): `release()`, `load_manifest()`, `load_benchmark()`, `list_benchmarks()`, and the `Manifest` and `ScenarioRef` models. The content hash is `content_hash()` in [`core/scenario.py`](../src/probelauf/core/scenario.py).

### Comparing runs

Page: [Comparing runs](concepts/08-comparing-runs.md).

- [`comparing/compare.py`](../src/probelauf/comparing/compare.py): `compare()`, `metrics()`, and the `Comparison`, `ScenarioComparison`, `ForbiddenCall`, `Outcome` and `Metrics` types. Both functions are pure: they take loaded runs and touch no files. `compare()` raises `CompareError` for runs that can't be compared.
- [`comparing/reports.py`](../src/probelauf/comparing/reports.py): `compare_report()` builds the `CompareReport` that `compare` prints, as JSON or for the terminal. `run_report()`, `run_list()` and `attempts_report()` build the models of `run`, `runs` and `show`. `run_table()` builds the `RunTable` of `table`, several runs side by side
- [`cli/render.py`](../src/probelauf/cli/render.py): the terminal view of each model

### Project setup

Page: [Project setup](concepts/09-project-setup.md).

[`project/settings.py`](../src/probelauf/project/settings.py): `ExtractorEndpoint`, `DrafterEndpoint`, `OptimizerEndpoint` and `find_env_file()`. [`project/config.py`](../src/probelauf/project/config.py): `load_project()`, `Project` (with `scenarios_dir`, `configs_dir`, `benchmarks_dir`, `runs_dir`, `make_environment()`, `make_agent()` and `make_trace_source()`), `import_factory()`, `load_agent_config()`

### CLI

Page: [CLI](concepts/10-cli.md).

[`cli/app.py`](../src/probelauf/cli/app.py), built with Typer. Every command is a thin wrapper around the Python API, so all of it can be used directly from Python: `init_project()`, `validate_project()`, `run()`, `release()`, `resolve_run()` (a run id or `config@benchmark`), `compare()`, `draft_traces()`. Each command's result is one output model, the same one `-f json` prints: `ProjectValidation`, `Manifest`, `RunReport`, `RunList`, `AttemptsReport`, `CompareReport`, `DraftRunSummary` and `DraftList`. The builders for the run models are `run_report()`, `run_list()`, `attempts_report()` and `compare_report()`. `run()` and `draft_traces()` report their progress as events to an `on_event` listener (`RunStarted`, `AttemptFinished`, …. `TraceStarted`, `DraftWritten`, …), never by printing. The terminal view is rendered with rich in [`cli/render.py`](../src/probelauf/cli/render.py).

### Drafting from traces

Page: [Drafting from traces](concepts/12-drafting.md).

| Module | Contents |
|---|---|
| [`drafting/trace.py`](../src/probelauf/drafting/trace.py) | `Trace`, `TraceSource`, `JsonTraceSource` (the built-in format), `load_traces()`, `parse_trace()`, `read_trace_file()` |
| [`drafting/cut.py`](../src/probelauf/drafting/cut.py) | `select_cut()` |
| [`drafting/scaffold.py`](../src/probelauf/drafting/scaffold.py) | `build_scaffold()`, `fixtures_from_calls()` |
| [`drafting/draft.py`](../src/probelauf/drafting/draft.py) | the drafter prompt, `DraftProposal` (the judgment part), `draft_scenario()` with the recorded-calls path and the retry loop |
| [`drafting/truth.py`](../src/probelauf/drafting/truth.py) | `compute_ground_truth()`, `state_predicates()` |
| [`drafting/pipeline.py`](../src/probelauf/drafting/pipeline.py) | `draft_traces()` (the pipeline), `validate_draft()` |
| [`drafting/review.py`](../src/probelauf/drafting/review.py) | draft and review files, `approve()`, `reject()`, `processed_trace_ids()` |
| [`llm.py`](../src/probelauf/llm.py) | `JsonCompleter`, the model client of drafter, extractor and optimizer. `ClaudeCodeCompleter`, the optimizer's on Claude Code |

### Optimizing prompts

Page: [Optimizing prompts](concepts/14-optimizing.md).

| Module | Contents |
|---|---|
| [`core/split.py`](../src/probelauf/core/split.py) | `split_of()`, `in_split()`: the training and test set |
| [`optimizing/prompts.py`](../src/probelauf/optimizing/prompts.py) | `Prompts`, `read_prompts()`, `apply_prompts()`: prompts in and out of an agent config |
| [`optimizing/evaluate.py`](../src/probelauf/optimizing/evaluate.py) | `Evaluator`, `Evaluation`, `AttemptFeedback`: running prompts on a set |
| [`optimizing/optimizer.py`](../src/probelauf/optimizing/optimizer.py) | the `Optimizer` protocol, `LlmOptimizer`, `load_optimizer()` |
| [`optimizing/optimize.py`](../src/probelauf/optimizing/optimize.py) | `optimize()`, the acceptance rule `judge()`, `OptimizationReport` |
| [`optimizing/events.py`](../src/probelauf/optimizing/events.py) | what an optimization reports while it works |

`run()` takes a `split`, and `run_set_up()` runs scenarios in an environment that is already set up, which the `Evaluator` uses for one run after another.

### Errors

Page: [Errors](concepts/errors.md).

Each subpackage defines its errors in its own `exceptions.py`: [`core`](../src/probelauf/core/exceptions.py), [`project`](../src/probelauf/project/exceptions.py), [`running`](../src/probelauf/running/exceptions.py), [`comparing`](../src/probelauf/comparing/exceptions.py), [`drafting`](../src/probelauf/drafting/exceptions.py), [`optimizing`](../src/probelauf/optimizing/exceptions.py). `ProbelaufError` and `LlmError` are in [`exceptions.py`](../src/probelauf/exceptions.py). The runner wraps exceptions into `AttemptError`s in [`running/run.py`](../src/probelauf/running/run.py).
