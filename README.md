<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo-dark.svg">
    <img src="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo.svg" alt="Probelauf" height="64">
  </picture>
</h1>

**Test your agent before your users do.**

Probelauf tests AI agents that work with tools, such as a support assistant in front of your database. It turns real conversations into tests. Change the prompt, the tools or the model, run the tests, and Probelauf shows you, test by test, what broke and what got better. Or let it find a better prompt: a model rewrites the prompt from the failed tests, and Probelauf keeps it only if more tests pass.

**[Documentation](https://paraaa.github.io/probelauf/)** | [Quickstart](https://paraaa.github.io/probelauf/concepts/quickstart) | [Tutorial](https://paraaa.github.io/probelauf/tutorial/)

![The probelauf compare report: a red box at the top lists a forbidden send_reminder call. The success rate drops from 100% to 97%. One test got worse, from 3 of 3 to 2 of 3](https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/images/quickstart-compare.svg)

*A prompt edit meant to make a support assistant "more efficient": in one of three tries, it sent a payment reminder to the wrong one of two customers called Mark.*

## How it works

1. **Real situations.** `probelauf draft` turns rated conversations from your service into test cases. You review and approve each one.
2. **A known right answer.** Each test starts from fixed data and a fixed date. Probelauf works out the right result by running the correct steps against your system, not by asking a model.
3. **Several tries.** Every test runs several times, so one lucky or unlucky answer doesn't decide.
4. **A clear report.** `probelauf compare` shows what broke, what got worse and what got better, and every action the agent should never have taken.
5. **A better prompt.** `probelauf optimize` lets a model rewrite the prompt and the tool descriptions from the failed tests. Probelauf keeps a proposal only if more tests pass, checks it on tests the model never saw, and writes it as a new config for you to adopt.

## Try it

The repository ships an example to test: a small invoicing system with a support agent, a reasonable config and a deliberately worse one. You need [uv](https://docs.astral.sh/uv/) and an OpenAI-compatible model server, e.g. [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b`.

```bash
git clone https://github.com/Paraaa/probelauf.git && cd probelauf
uv sync
cp .env.example .env                              # point it at your model server
cd examples/invoicing
uv run probelauf run -c baseline -b v1 -k 3
uv run probelauf run -c degraded -b v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1  # what the worse config broke
```

The [quickstart](https://paraaa.github.io/probelauf/concepts/quickstart) explains each step and the output.

## Test your own agent

Probelauf isn't on PyPI yet. Until the first release, install it from this repository. In your agent's project:

```bash
uv add git+https://github.com/Paraaa/probelauf   # or: pip install git+https://github.com/Paraaa/probelauf
uv run probelauf init      # creates .probelauf/ with adapter templates to fill in
```

Two small adapters connect your system: one resets and reads your data, one talks to your agent. [Integrating your own system](https://paraaa.github.io/probelauf/concepts/11-integrating) walks through them. Or let a coding agent write them: the Claude Code skill in [`skills/probelauf-integrate`](https://github.com/Paraaa/probelauf/blob/main/skills/probelauf-integrate/SKILL.md) surveys your code, writes the adapters and first tests, and checks them. `probelauf init --skills` installs it. The [tutorial](https://paraaa.github.io/probelauf/tutorial/) does both on example systems.

## Commands

Run them anywhere inside a project, i.e. below a `.probelauf/` folder. Every command takes `-f json` for its result as JSON.

| Command | Does |
|---|---|
| `probelauf init [PATH]` | Creates `.probelauf/` with a config, an example scenario and adapter templates |
| `probelauf validate [--env]` | Checks scenarios, configs, adapters and benchmarks |
| `probelauf run -c CONFIG [-b BENCHMARK] [-k N] [--only GLOB]` | Runs every scenario k times and shows the result |
| `probelauf runs` | Lists the runs |
| `probelauf show RUN [SCENARIO] [--failed]` | A run's summary, or attempts in detail: checks, tool calls, reply, data changes |
| `probelauf release NAME` | Freezes the current scenarios as a benchmark, e.g. `v1` |
| `probelauf compare BASELINE CANDIDATE` | What broke, got worse or got better between two runs |
| `probelauf draft` / `drafts` | Drafts scenarios from recorded conversations / lists them for review |
| `probelauf approve ID` / `reject ID --reason TEXT` | Accepts a draft as a scenario / deletes it and records why |

`RUN`, `BASELINE` and `CANDIDATE` are a run id or `config@benchmark`, e.g. `baseline@v1`. The [CLI reference](https://paraaa.github.io/probelauf/concepts/10-cli) has every option.

## Development

```bash
uv sync                                       # core, examples and dev tools
uv run pytest                                 # offline tests; no model needed
uv run ruff check . && uv run ruff format --check .
uv run ty check
```

Changes go through pull requests. How the code is organised and why it's built this way: [architecture](https://paraaa.github.io/probelauf/architecture) and [decisions](https://paraaa.github.io/probelauf/decisions). [CLAUDE.md](https://github.com/Paraaa/probelauf/blob/main/CLAUDE.md) has the conventions.

## License

[Apache-2.0](https://github.com/Paraaa/probelauf/blob/main/LICENSE)
