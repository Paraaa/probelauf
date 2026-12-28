# Quickstart

This page gets Probelauf running on your own agent in as few steps as possible. To learn it properly, step by step on a ready-made example, follow the [tutorial](tutorial/index.md).

## What you need

- Python 3.13 or newer, and [uv](https://docs.astral.sh/uv/) or pip.
- Your agent and the tools it calls, for example an MCP server in front of a database.
- [Claude Code](https://code.claude.com/), installed and logged in. Probelauf uses it to draft tests, to read facts out of your agent's replies and to improve your prompt, and its skills can connect your system for you. Any LLM behind an OpenAI-compatible endpoint works instead, see [Project setup](concepts/09-project-setup.md#models-and-api-keys).

## 1. Install

In your agent's project:

```bash
uv add probelauf                     # or: pip install probelauf
uv run probelauf init --skills
```

`init` creates [`.probelauf/`](concepts/09-project-setup.md), the folder that holds everything Probelauf owns in your project: [`probelauf.toml`](concepts/09-project-setup.md#probelauf-toml), a `baseline` [agent config](concepts/04-agent.md#agent-configs), empty folders for [scenarios](concepts/02-scenario.md) and traces, and the adapters to fill in. `--skills` copies the [Claude Code skills](concepts/11-integrating.md#claude-code-skills) into `.claude/skills/`.

Probelauf's own models run on your installed Claude Code. `probelauf.toml` names them under `[models]`, where you can also pick any OpenAI-compatible LLM instead, see [Models and API keys](concepts/09-project-setup.md#models-and-api-keys).

## 2. Connect your system

Probelauf talks to your system through two adapters in `.probelauf/probelauf_adapters.py`. The [environment adapter](concepts/03-environment.md) sets your data up before each test and reads it afterwards. The [agent adapter](concepts/04-agent.md) sends your agent a message and returns its reply and tool calls. Let Claude Code write them. Start it in your project and ask:

> Integrate this system with Probelauf.

The `probelauf-integrate` skill reads your code, writes both adapters, a `baseline` config with your agent's prompt and two or three scenarios, and runs them until nothing fails with an error. A [run](concepts/06-run.md) repeats every scenario three times, because your agent doesn't answer the same way every time. To write the adapters yourself, see [Integrating your own system](concepts/11-integrating.md).

```bash
uv run probelauf validate
uv run probelauf run -c baseline
```

## 3. Check a change

The scenarios the skill wrote are enough to start. Freeze them as a [benchmark](concepts/07-benchmarks.md), so every run tests the same thing, and run your current agent on it:

```bash
uv run probelauf release v1
uv run probelauf run -c baseline -b v1
```

Copy `.probelauf/configs/baseline.yaml` to `candidate.yaml`, change the prompt or the model ([what a config holds](concepts/04-agent.md#agent-configs)), and compare:

```bash
uv run probelauf run -c candidate -b v1
uv run probelauf compare baseline@v1 candidate@v1
```

The report lists, scenario by scenario, what the change broke, what it fixed and every tool call the agent should never have made. [Comparing runs](concepts/08-comparing-runs.md) explains how to read it. To see why a scenario broke, look at its failed attempts:

```bash
uv run probelauf show candidate@v1 <scenario> --failed
```

That's the loop: change something, run, compare. The next two steps make the benchmark worth more.

## 4. Turn real conversations into tests

If you have conversations your agent had with users, put them into `.probelauf/traces/`, one JSON file each in [Probelauf's trace format](concepts/12-drafting.md#the-built-in-format), and draft scenarios from them:

```bash
uv run probelauf draft
```

Each draft comes with the evidence behind it and waits for your review ([what to check](concepts/12-drafting.md#review)). Ask Claude Code:

> Let's review the drafts.

The `probelauf-review` skill goes through them with you one by one, explains what each one tests and approves or rejects it once you've decided. Without Claude Code, use `probelauf drafts`, `approve` and `reject`, see [Drafting from traces](concepts/12-drafting.md#review).

A released benchmark never changes, so release the new scenarios as the next one and run your agent on it:

```bash
uv run probelauf release v2
uv run probelauf run -c baseline -b v2
```

## 5. Let Probelauf improve the prompt

```bash
uv run probelauf optimize -c baseline -b v2
```

A model reads the failed attempts and rewrites the system prompt and the tool descriptions. Probelauf keeps a proposal only if more scenarios pass, checks it on scenarios the model never saw, and writes the best one to `.probelauf/configs/baseline-optimized.yaml`. Compare it like any other config and adopt it if you like it.

The optimizer learns only from what fails, so give it several scenarios for every behaviour you care about, see [How many scenarios](concepts/14-optimizing.md#how-many-scenarios).

## Next

- [Tutorial](tutorial/index.md): every step on a ready-made invoicing system, from the first scenario to an optimized prompt.
- [Overview](concepts/01-overview.md): how the parts fit together.
- [CLI](concepts/10-cli.md): every command and option.
