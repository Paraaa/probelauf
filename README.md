<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo-dark.svg">
    <img src="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo.svg" alt="Probelauf" height="64">
  </picture>
</h1>

**Trial runs for your agents before they meet real users.**

Probelauf turns your tool-using agent's service into a benchmark that you run whenever you change the agent. It drafts scenarios from real conversations, a person approves each one (human in the loop), and it tells you per scenario what a change broke or fixed, graded deterministically from the end state.

Status: core v0.1. See the [documentation](https://paraaa.github.io/probelauf/), the [design decisions](https://github.com/Paraaa/probelauf/blob/main/docs/decisions.md) and the [example systems under test](https://github.com/Paraaa/probelauf/blob/main/examples/README.md).

## Setup

```bash
uv sync                                  # install core, examples and dev tools
uv run pytest                            # offline tests; e2e tests are deselected
uv run pytest -m e2e -s                  # end-to-end tests against the model from .env
uv run ruff check . && uv run ruff format --check .
uv run ty check                          # type check
```

## Integrating your system

`probelauf init` creates a project with adapter templates; [Integrating your own system](https://github.com/Paraaa/probelauf/blob/main/docs/concepts/11-integrating.md) walks through replacing them. The Claude Code skill in [`skills/probelauf-integrate`](https://github.com/Paraaa/probelauf/blob/main/skills/probelauf-integrate/SKILL.md) does the same with a coding agent: copy it into your project's `.claude/skills/`.

## Commands

Run inside a project, i.e. anywhere below a `.probelauf/` folder (e.g. `cd examples/invoicing`). `probelauf init` creates one.

| Command | Does |
|---|---|
| `probelauf init [PATH]` | Creates `.probelauf/` with a config, an example scenario and adapter templates to fill in |
| `probelauf validate` | Checks scenarios, configs, adapter factories and benchmarks |
| `probelauf run -c CONFIG [-b BENCHMARK] [-k N] [--only GLOB]` | Runs the scenarios k times; without `-b` it's a draft run over the current scenarios |
| `probelauf runs [-c CONFIG] [-b BENCHMARK]` | Lists runs with config, benchmark, environment and success rate |
| `probelauf show RUN [SCENARIO] [--repeat N] [--failed] [--format json]` | A run's summary, or attempts in detail: checks, history, tool calls, reply, state diff |
| `probelauf release NAME` | Freezes the current scenarios as benchmark `NAME` |
| `probelauf compare BASELINE CANDIDATE [--format json]` | Success rate change, forbidden calls, and per scenario: broke, worse, fixed or noise |
| `probelauf draft [--only GLOB] [--limit N]` | Drafts scenarios from new production traces into `drafts/` for review |
| `probelauf drafts` | Lists drafts with archetype, validation status and source trace |
| `probelauf approve ID` | Validates a draft and moves it to `scenarios/` |
| `probelauf reject ID --reason TEXT [--redraft]` | Deletes a draft and records why, for the drafter; `--redraft` drafts its trace again |

`RUN`, `BASELINE` and `CANDIDATE` are a run id or `config@benchmark`, e.g. `baseline@v1` or `baseline@draft`. Global options go before the command: `--project PATH`, `--debug`, `--version`. Details are in [CLI](https://github.com/Paraaa/probelauf/blob/main/docs/concepts/10-cli.md) and [Drafting from traces](https://github.com/Paraaa/probelauf/blob/main/docs/concepts/12-drafting.md).

```bash
cd examples/invoicing
uv run probelauf run -c baseline -b v1 -k 3
uv run probelauf run -c degraded -b v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1  # what degraded broke
```
