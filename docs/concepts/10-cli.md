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
| `validate [--env]` | Checks scenarios, configs, adapter factories, the policy config and benchmarks, and warns about drafts that don't load. With `--env` it also starts the environment and re-runs the tool calls in each scenario's history against its fixtures (needs a [`DraftingEnvironment`](12-drafting.md)). Exit `1` on any error. |
| `release NAME` | Freezes the current scenarios as benchmark `NAME`, recording the environment version. |
| `run -c CONFIG [-b BENCHMARK] [-k N] [--only GLOB]` | Runs the scenarios and prints one line per attempt, then a summary. Without `-b` it's a draft run. |
| `runs [-c CONFIG] [-b BENCHMARK]` | Lists runs, oldest first: id, config, benchmark, environment, k, success rate. |
| `show RUN [SCENARIO] [--repeat N] [--failed]` | A run's summary, or attempts in detail: checks, conversation history, tool calls, reply, extracted facts, state diff. `--repeat` picks one repeat, `--failed` only attempts that didn't pass. Both work without a scenario: `show RUN --failed` shows every failed attempt of the run. |
| `compare BASELINE CANDIDATE` | The comparison report. |
| `draft [--only GLOB] [--limit N]` | Drafts scenarios from new traces into `drafts/`, with a review file each, and shows progress and the estimated time left. `--limit` caps the number of traces per run. See [Drafting from traces](12-drafting.md). |
| `drafts` | Lists the drafts waiting for review, with archetype, validation status and source trace. |
| `approve ID` | Validates a draft and moves it to `scenarios/`. |
| `reject ID --reason TEXT [--redraft]` | Deletes a draft and records the reason in `drafts/rejected.jsonl` for the drafter. With `--redraft`, its trace is drafted again on the next `draft`. |
| `gate BASELINE CANDIDATE` | The same report, then exits with the decision code. |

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
uv run probelauf run -c baseline --only my-scenario-001 -k 1
uv run probelauf show baseline@draft my-scenario-001
```

If it fails, read the transcript. Decide whether it's an agent weakness worth keeping, or a scenario mistake to fix.

### Releasing a benchmark

```bash
uv run probelauf validate
uv run probelauf release v1
git add .probelauf/benchmarks/v1.json && git commit -m "Release benchmark v1"
uv run probelauf run -c baseline -b v1        # the baseline everything is compared against
```

### Testing a change

```bash
# a config change: create .probelauf/configs/candidate.yaml
uv run probelauf run -c candidate -b v1
uv run probelauf compare baseline@v1 candidate@v1
uv run probelauf show candidate@v1 <a broke scenario>
```

For an environment change (server code, tool descriptions), keep the config, commit the code change, and run the same config again. The report then shows `changed environment`. Use run ids to pick the two runs, since both have the same `config@benchmark`.

### In CI

```bash
uv run probelauf run -c candidate -b v1
uv run probelauf gate baseline@v1 candidate@v1   # the job fails on 1, 2 or 3
```

## In the code

[`cli.py`](../../src/probelauf/cli.py), built with Typer. Every command is a thin wrapper around the Python API: `run()`, `release()`, `load_run()`, `compare()`, `gate()` and `format_report()` can be used directly from Python.
