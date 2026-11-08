# 12 — CLI

**Goal:** Every core workflow is available from the command line.

**Depends on:** 07, 08, 11

## Scope

`src/probelauf/cli.py` (Typer). All commands run in the project found by searching upwards from the current directory for `.probelauf/probelauf.toml`; `--project PATH` overrides that. `.env` is loaded from the project root (the folder that contains `.probelauf/`), then from the CWD.

| Command | Behaviour |
|---|---|
| `probelauf validate` | loads all scenarios and the config files, reports errors with file names; exit 1 on error |
| `probelauf release NAME` | creates `benchmarks/NAME.json` with `released_against_environment` from `make_environment().version()`; prints the scenario count |
| `probelauf run --config NAME [--benchmark NAME] [-k N] [--only GLOB]` | runs and prints the run id; without `--benchmark` it's a draft run |
| `probelauf runs [--config NAME] [--benchmark NAME]` | lists runs: id, config, benchmark, env version, success rate |
| `probelauf compare A B` | prints the report. `A`/`B` are run ids or `config@benchmark` (the latest matching run). |
| `probelauf gate A B` | same report, then exits with the gate code (0/1/2/3) |
| `probelauf show RUN [SCENARIO]` | run summary, or one scenario's transcripts and check details |

Errors (missing project, unknown config, benchmark mismatch) print one clear line, without a traceback unless `--debug` is set.

## Out of scope

Interactive review, HTML reports, `draft`/`optimize` commands.

## Done when

CLI tests with Typer's `CliRunner` against a fake project (the fake adapters from task 03 referenced via `.probelauf/probelauf.toml`) cover:
- `validate`
- `release`
- `run`
- `runs`
- `compare` with the `config@benchmark` resolution
- the `gate` exit codes
- `show`
