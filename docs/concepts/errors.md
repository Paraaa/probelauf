# Errors

Every error Probelauf raises derives from `ProbelaufError`. The CLI prints it as one line, `error: <message>`, and exits with `1`; `--debug` shows the full traceback instead. The message names the file, field or value at fault, so it's usually enough to fix the cause.

Errors come in two kinds:

- **Errors that stop a command**: a project, scenario, config or run is invalid or missing. You fix the cause and run the command again.
- **Errors that end a single attempt** (`AttemptError`): the environment, the agent adapter or grading raised during one attempt. The run records the attempt as `error` and goes on with the next one. They never count as agent failures (see [Run](06-run.md#result-statuses)).

All classes are importable from `probelauf`, e.g. `from probelauf import ConfigError`.

```
ProbelaufError
├── LlmError
├── ScenarioError                        core
├── ConfigError, StoreError              project
├── RunError                             running
│   └── SetupError
├── ExtractionError
├── AttemptError
│   ├── ResetError
│   ├── SnapshotError
│   ├── AgentError
│   └── GradingError
├── CompareError                         comparing
├── TraceError, ScaffoldError,           drafting
│   GroundTruthError, DraftError, ReviewError
└── OptimizeError, ProposalError         optimizing
```

## Scenarios (`core`)

| Error | Meaning | Typical causes |
|---|---|---|
| `ScenarioError` | A scenario file can't be loaded or is invalid. | Invalid YAML; the top level isn't a mapping; a field is missing, unknown or has the wrong type (the message is pydantic's, with the field's path); `scenarios/` isn't a directory. |

`probelauf validate` reports every invalid scenario at once; `run` stops at the first one.

## Project and storage (`project`)

| Error | Meaning | Typical causes |
|---|---|---|
| `ConfigError` | The project, a factory or an agent config is missing or invalid. | No `.probelauf/probelauf.toml` in the current directory or its parents; invalid TOML; a factory isn't `module:function`, can't be imported, isn't callable or returns an object that doesn't implement `Environment`, `AgentUnderTest` or `TraceSource`; an agent config doesn't exist or isn't a YAML mapping; both `[adapters] traces` and `[draft] traces_dir` are set, or neither is when drafting; `[draft] policy_config` is missing; the environment can't draft (no `describe()` and `call_tool()`); a model setting from `.env` is missing or invalid, e.g. `run` on scenarios with `answer_facts` without `PROBELAUF_EXTRACTOR_*`; `init` would overwrite a file. |
| `StoreError` | A benchmark or run is missing, invalid, or would be overwritten. | `release` with no scenarios, with a name that's already released, or with scenarios that pass without any action (see [Benchmarks](07-benchmarks.md)); a released scenario was changed without a version bump, or bumped since; an unknown run id, or no complete run for `config@benchmark`; `draft` used as a benchmark name. |

## Running (`running`)

These stop a run before any attempt starts:

| Error | Meaning | Typical causes |
|---|---|---|
| `RunError` | A run can't start. | No scenarios, or none match `--only`. |
| `SetupError` | The environment's `setup()` raised. A `RunError`. | The server doesn't start, a port is taken, the database file can't be created. `teardown()` still runs. |
| `ExtractionError` | The fact extractor is missing, can't be reached, or returned invalid output twice. | The extractor's model server is down or doesn't follow the JSON schema; grading is called with `answer_facts` but without an extractor (from Python; the CLI raises a `ConfigError` before the run instead). Raised inside grading, so in a run it shows up as a `GradingError`. |

### Errors of a single attempt

The runner catches these and records the attempt with status `error`, the class name as `error_type` and the message as `error`. The message starts with the exception behind it, e.g. `AgentError: APIConnectionError: Connection error.` `probelauf show` and `compare` count them by type.

| Error | Raised when | Look at |
|---|---|---|
| `ResetError` | `env.reset(scenario)` raised. | Your environment adapter: fixtures that don't fit the schema (unknown table or column, `NOT NULL`, `FOREIGN KEY`), a server that stopped. |
| `SnapshotError` | `env.snapshot()` raised, before or after the agent's turn (the message says which). | Your environment adapter, or a server that crashed during the turn. |
| `AgentError` | `agent.send(...)` raised. | The model server (down, wrong model name, timeout) or a bug in your agent adapter. Probelauf can't tell these apart, so neither counts as an agent failure. |
| `GradingError` | Grading raised. | Almost always the fact extractor (see `ExtractionError` above). |

Your own adapters don't need to raise these classes: any exception from `reset()`, `snapshot()` or `send()` is wrapped in the matching one. An adapter can raise them itself to give a clearer message.

If more than 10 % of a run's attempts are errors, `compare` warns that the comparison may not hold (see [Comparing runs](08-comparing-runs.md)).

## Comparing (`comparing`)

| Error | Meaning | Typical causes |
|---|---|---|
| `CompareError` | Two runs can't be compared. | One of them is a `draft` run; they ran on different benchmarks, or on different scenario sets (one on the training set, one on all scenarios). |

## Drafting (`drafting`)

| Error | Meaning | Typical causes |
|---|---|---|
| `TraceError` | A trace or the trace source is invalid. | `traces_dir` isn't a directory; a trace file isn't valid JSON or doesn't match the [trace format](12-drafting.md#the-built-in-format); a `TraceSource` yields something other than a `Trace`, or the same trace id twice. Stops `draft`; `validate` reports it. |
| `ScaffoldError` | The scaffold for the turn under test can't be built. | The trace's feedback sits on a user turn, or no user message comes before the rated turn; the environment's `fixtures_from_calls` raised or returned an unknown table or column. Drafting that trace fails with this message. |
| `GroundTruthError` | A draft's fixtures, reference calls and expectations don't fit together. | Fixtures can't be seeded; a reference call fails on the fixtures (or succeeds despite `expect_error: true`); the fixtures change what the agent already saw in the history; `end_state` doesn't hold after the reference calls, or they change nothing; `state_unchanged` is set but they change the state; an expected answer fact appears in no reference call result; a reference call uses a forbidden tool or exceeds `max_steps`. |
| `DraftError` | The drafter's proposal can't be turned into a valid scenario. | Invalid JSON or schema; `cut_turn` isn't an assistant turn; an unknown table or column in `extra_fixtures`; the scenario would pass without any action. |
| `ReviewError` | A draft is missing, invalid, or would overwrite something. | `approve` or `reject` with an unknown draft id; a draft edited into an invalid scenario, or whose `id` no longer matches its file name; a scenario with that id already exists; `reject` without `--reason`. |

`GroundTruthError` and `DraftError` don't stop `draft`. Their message goes back to the drafter as feedback, up to `max_retries` times. If no attempt succeeds, the trace counts as failed, the last message is shown, and `draft` goes on with the next trace (see [Drafting from traces](12-drafting.md)).

## Optimizing (`optimizing`)

| Error | Meaning | Typical causes |
|---|---|---|
| `OptimizeError` | An optimization can't start. | The output config already exists (choose another with `--out`); the training or test set is empty (change `test_share`); the config has no `system_prompt`, or its description overrides aren't a mapping of known tool names to strings. |
| `ProposalError` | An optimizer proposed prompts that can't be used. | The model's reply isn't valid JSON, also after one retry; it names an unknown tool, leaves a description empty, or changes descriptions the agent can't override. Doesn't stop `optimize`: the round is skipped and the report says why. |

## Models

| Error | Meaning | Typical causes |
|---|---|---|
| `LlmError` | A request to a model server failed. | Server not running or wrong `base_url`, unknown model name, rejected request. Stops `draft` when the drafter fails; for the extractor it becomes an `ExtractionError`; for the optimizer, `optimize` skips the round and the report says why. |

## In the code

Each subpackage defines its errors in its own `exceptions.py`: [`core`](../../src/probelauf/core/exceptions.py), [`project`](../../src/probelauf/project/exceptions.py), [`running`](../../src/probelauf/running/exceptions.py), [`comparing`](../../src/probelauf/comparing/exceptions.py), [`drafting`](../../src/probelauf/drafting/exceptions.py), [`optimizing`](../../src/probelauf/optimizing/exceptions.py). `ProbelaufError` and `LlmError` are in [`exceptions.py`](../../src/probelauf/exceptions.py). The runner wraps exceptions into `AttemptError`s in [`running/run.py`](../../src/probelauf/running/run.py).
