<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo-dark.svg">
    <img src="https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/brand/probelauf-logo.svg" alt="Probelauf" height="64">
  </picture>
</h1>

**Test your agent before your users do.**

Probelauf tests AI agents that work with tools, such as a support assistant in front of your database. It turns real conversations into tests. Change the prompt, the tools or the model, run the tests, and Probelauf shows you, test by test, what broke and what got better. Or let it find a better prompt: a model rewrites the prompt from the failed tests, and Probelauf keeps it only if more tests pass.

**[Documentation](https://paraaa.github.io/probelauf/)** | [Quickstart](https://paraaa.github.io/probelauf/quickstart) | [Tutorial](https://paraaa.github.io/probelauf/tutorial/)

![The probelauf compare report: a red box at the top lists a forbidden send_reminder call. The success rate drops from 100% to 97%. One test got worse, from 3 of 3 to 2 of 3](https://raw.githubusercontent.com/Paraaa/probelauf/main/docs/public/images/quickstart-compare.svg)

*A prompt edit meant to make a support assistant "more efficient": in one of three tries, it sent a payment reminder to the wrong one of two customers called Mark.*

## How it works

1. **Real situations.** `probelauf draft` turns rated conversations from your service into test cases. You review and approve each one.
2. **A known right answer.** Each test starts from fixed data and a fixed date. Probelauf works out the right result by running the correct steps against your system, not by asking a model.
3. **Several tries.** Every test runs several times, so one lucky or unlucky answer doesn't decide.
4. **A clear report.** `probelauf compare` shows what broke, what got worse and what got better, and every action the agent should never have taken.
5. **A better prompt.** `probelauf optimize` lets a model rewrite the prompt and the tool descriptions from the failed tests. Probelauf keeps a proposal only if more tests pass, checks it on tests the model never saw, and writes it as a new config for you to adopt.

## Get started

You need Python 3.13 or newer. Probelauf's own models run on your installed [Claude Code](https://code.claude.com/) by default, or on [any OpenAI-compatible endpoint](https://paraaa.github.io/probelauf/concepts/09-project-setup#models-and-api-keys). In your agent's project:

```bash
uv add probelauf                 # or: pip install probelauf
uv run probelauf init --skills   # creates .probelauf/ and copies the Claude Code skills
```

Two small adapters connect your system: one sets up and reads your data, one talks to your agent. Ask Claude Code to "integrate this system with Probelauf", and the [`probelauf-integrate`](https://github.com/Paraaa/probelauf/blob/main/skills/probelauf-integrate/SKILL.md) skill writes them, with a first config and first tests. Connect only a copy of your system that exists for testing, because Probelauf deletes its data before every attempt. The [quickstart](https://paraaa.github.io/probelauf/quickstart) goes on from there to drafting tests, comparing a change and improving the prompt. To learn every step on a ready-made example, follow the [tutorial](https://paraaa.github.io/probelauf/tutorial/).

## Commands

Run them anywhere inside a project, i.e. below a `.probelauf/` folder. Every command takes `-f json` for its result as JSON.

| Command | Does |
|---|---|
| `probelauf init [PATH] [--skills]` | Creates `.probelauf/` with `probelauf.toml`, a baseline config and the adapters to fill in. `--skills` adds the Claude Code skills |
| `probelauf validate [--env]` | Checks scenarios, configs, adapters and benchmarks |
| `probelauf run -c CONFIG [-b BENCHMARK] [-k N] [--only GLOB]` | Runs every scenario k times and shows the result |
| `probelauf runs` | Lists the runs |
| `probelauf show RUN [SCENARIO] [--failed]` | A run's summary, or attempts in detail: checks, tool calls, reply, data changes |
| `probelauf release NAME` | Freezes the current scenarios as a benchmark, e.g. `v1` |
| `probelauf compare BASELINE CANDIDATE` | What broke, got worse or got better between two runs |
| `probelauf table RUN RUN [RUN ...]` | Several runs side by side, one column per config |
| `probelauf draft` / `drafts` | Drafts scenarios from recorded conversations / lists them for review |
| `probelauf approve ID` / `reject ID --reason TEXT` | Accepts a draft as a scenario / deletes it and records why |
| `probelauf optimize -c CONFIG -b BENCHMARK` | Lets a model improve the config's prompt and tool descriptions, and writes the best one as a new config |

`RUN`, `BASELINE` and `CANDIDATE` are a run id or `config@benchmark`, e.g. `baseline@v1`. The [CLI reference](https://paraaa.github.io/probelauf/concepts/10-cli) has every option.

## Development

```bash
uv sync                                       # core, examples and dev tools
uv run pytest                                 # offline tests, no model needed
uv run ruff check . && uv run ruff format --check .
uv run ty check
```

Changes go through pull requests. How the code is organised and why it's built this way: [architecture](https://paraaa.github.io/probelauf/architecture) and [decisions](https://paraaa.github.io/probelauf/decisions). [CLAUDE.md](https://github.com/Paraaa/probelauf/blob/main/CLAUDE.md) has the conventions.

## License

[Apache-2.0](https://github.com/Paraaa/probelauf/blob/main/LICENSE)
