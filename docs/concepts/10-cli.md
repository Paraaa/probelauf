# 10. CLI

Everything is available through the `probelauf` command. Run it with `uv run probelauf ...` inside a project (see [Project setup](09-project-setup.md)).

## Global options

| Option | Meaning |
|---|---|
| `--project PATH` | Use this project instead of searching upwards from the current directory. |
| `--debug` | Show full tracebacks instead of one-line errors. |
| `--version` | Print the version. |

Global options go before the command: `probelauf --debug run -c baseline`.

## Commands

| Command | Does |
|---|---|
| `init [PATH]` | Creates `.probelauf/` in `PATH` (default: the current directory) with `probelauf.toml`, a `baseline` config, an example scenario and adapter templates to fill in. Refuses to overwrite an existing project. |
| `validate [--env]` | Checks scenarios, configs, adapter factories, the policy config and benchmarks, and warns about drafts that don't load. With `--env` it also starts the environment and re-runs the tool calls in each scenario's history against its fixtures (needs a [`DraftingEnvironment`](12-drafting.md)). Exit `1` on any error. |
| `release NAME` | Freezes the current scenarios as benchmark `NAME`, recording the environment version. |
| `run -c CONFIG [-b BENCHMARK] [-k N] [--only GLOB]` | Runs the scenarios and prints one line per attempt, then a summary. Without `-b` it's a draft run. |
| `runs [-c CONFIG] [-b BENCHMARK]` | Lists runs, oldest first: id, config, benchmark, environment, k, success rate. |
| `show RUN [SCENARIO] [--repeat N] [--failed] [--format text\|json]` | A run's summary, or attempts in detail: checks, conversation history, tool calls, reply, extracted facts, state diff. `--repeat` picks one repeat, `--failed` only attempts that didn't pass. Both work without a scenario: `show RUN --failed` shows every failed attempt of the run. `--format json` prints the run's metadata and results, or a list of `{result, transcript}`. |
| `compare BASELINE CANDIDATE [--format text\|md\|json]` | The comparison report. `md` is meant for a pull request comment, `json` for other tools (see [the JSON report](08-comparing-runs.md#the-json-report)). |
| `draft [--only GLOB] [--limit N]` | Drafts scenarios from new traces into `drafts/`, with a review file each, and shows progress and the estimated time left. `--limit` caps the number of traces per run. See [Drafting from traces](12-drafting.md). |
| `drafts` | Lists the drafts waiting for review, with archetype, validation status and source trace. |
| `approve ID` | Validates a draft and moves it to `scenarios/`. |
| `reject ID --reason TEXT [--redraft]` | Deletes a draft and records the reason in `drafts/rejected.jsonl` for the drafter. With `--redraft`, its trace is drafted again on the next `draft`. |
| `gate BASELINE CANDIDATE [--format text\|md\|json]` | The same report, then exits with the decision code, in every format. |

`RUN`, `BASELINE` and `CANDIDATE` are a run id, or `config@benchmark` for the newest complete run of that config on that benchmark, e.g. `baseline@v1` or `baseline@draft`.

## Exit codes

| Command | Exit code |
|---|---|
| any, on success | `0` |
| any, on an error (no project, unknown config, invalid scenario, …) | `1`, with one `error: ...` line on stderr |
| `validate` with problems | `1` |
| `gate` | `0` pass, `1` review, `2` block, `3` invalid. Errors also exit `3`, so CI never reads a broken setup as "review". |

`run` exits `0` even if attempts fail: failing scenarios are results, not errors.

## Workflows

### Trying out a new scenario

After writing `.probelauf/scenarios/my-scenario-001.yaml` (see [Writing scenarios](./13-writing-scenarios.md)), check that it loads and run it once:

```bash
uv run probelauf validate
uv run probelauf validate --env      # only if the scenario has a history with tool calls
uv run probelauf run -c baseline --only my-scenario-001 -k 1
uv run probelauf show baseline@draft my-scenario-001
```

`validate --env` re-runs the tool calls in `user.history` against the scenario's fixtures and reports where a result differs from the recorded one, i.e. where the fixtures don't match the conversation.

If the run fails, read the transcript. Decide whether it's an agent weakness worth keeping, or a scenario mistake to fix.

### Drafting scenarios from traces

```bash
uv run probelauf draft --limit 5          # draft up to 5 new traces into drafts/
uv run probelauf drafts                   # what's waiting, with validation status
# read drafts/<id>.review.md, edit drafts/<id>.yaml if needed
uv run probelauf approve <id>             # moves it to scenarios/
uv run probelauf reject <id> --reason "the customer asked for open invoices only"
```

Every draft needs a person's decision: read the review file, especially the fixtures the drafter added and the facts marked *confirm by hand*. A rejection reason is shown to the drafter next time, so write it as feedback. Add `--redraft` to have the trace drafted again. Commit `drafts/` and `rejected.jsonl`, so the review can happen in a pull request. See [Drafting from traces](12-drafting.md).

### Releasing a benchmark

```bash
uv run probelauf validate
uv run probelauf release v1
git add .probelauf/benchmarks/v1.json && git commit -m "Release benchmark v1"
uv run probelauf run -c baseline -b v1        # the baseline everything is compared against
```

### Changing a released scenario

A release is immutable, so a fix to a released scenario means a new benchmark:

```bash
# edit .probelauf/scenarios/my-scenario-001.yaml and bump its version
uv run probelauf validate                     # warns that v1 can no longer be loaded
uv run probelauf release v2
git add .probelauf/ && git commit -m "Release benchmark v2"
uv run probelauf run -c baseline -b v2        # new baseline; v1 results aren't comparable
```

New scenarios also go in with a new release; they're ignored by older benchmarks. See [Benchmarks and versioning](07-benchmarks.md#changing-a-scenario).

### Testing a config change

```bash
# create .probelauf/configs/candidate.yaml
uv run probelauf run -c candidate -b v1
uv run probelauf compare baseline@v1 candidate@v1
uv run probelauf show candidate@v1 <a broke scenario> --failed
```

### Testing an environment change

For a change to the server code or the tool descriptions, keep the config and run it again on the new code:

```bash
uv run probelauf runs -c baseline -b v1       # note the id of the run before the change
# change the server, commit it
uv run probelauf run -c baseline -b v1
uv run probelauf compare <old run id> baseline@v1
```

Both runs are `baseline@v1`, so `baseline@v1` now means the new one, and the old one has to be named by id. The report shows `changed environment`.

### Looking into a noisy scenario

A `noise` scenario passes in some repeats and fails in others. To see how often and why, run it alone with more repeats:

```bash
uv run probelauf run -c candidate -b v1 --only my-scenario-001 -k 10
uv run probelauf show <run id> my-scenario-001 --failed
```

Use the run id printed at the end of the run: the filtered run is complete, so it's now also what `candidate@v1` refers to. Run the full benchmark again before the next `compare` or `gate`, otherwise the other scenarios are `missing`.

### In CI

```bash
uv run probelauf run -c candidate -b v1
uv run probelauf gate baseline@v1 candidate@v1   # the job fails on 1, 2 or 3
```

To post the result on the pull request, write it as Markdown and keep the exit code:

```bash
uv run probelauf gate baseline@v1 candidate@v1 --format md > gate.md; code=$?
gh pr comment "$PR" --body-file gate.md
exit $code
```

## In the code

[`cli.py`](../../src/probelauf/cli.py), built with Typer. Every command is a thin wrapper around the Python API, so all of it can be used directly from Python: `init_project()`, `validate_project()`, `run()`, `release()`, `resolve_run()` (a run id or `config@benchmark`), `compare()`, `gate()`, and for the output `format_report()`, `format_report_markdown()`, `format_report_json()`, `format_run()`, `format_run_json()`, `format_run_list()` and `format_attempt()`.
