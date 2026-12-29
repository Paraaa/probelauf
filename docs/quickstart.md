# Quickstart

This page gets Probelauf running on your own agent in as few steps as possible. To learn it properly, step by step on a ready-made example, follow the [tutorial](tutorial/index.md).

## What you need

- Python 3.13 or newer, and [uv](https://docs.astral.sh/uv/) or pip.
- Your agent and the tools it calls, for example an MCP server in front of a database, running locally.
- [Claude Code](https://code.claude.com/), installed and logged in. Probelauf uses it to draft tests, to read facts out of your agent's replies and to improve your prompt, and its skills can connect your system for you. Any LLM behind an OpenAI-compatible endpoint works instead, see [Project setup](concepts/09-project-setup.md#models-and-api-keys).

::: warning Never connect production data
Probelauf resets your system before every attempt: whatever it has stored is deleted and replaced by the test's own data. Connect only a copy that exists for testing, and make sure that nothing your agent does there reaches the outside world, such as emails or payments.
:::

## 1. Install

In your agent's project:

```bash
uv add probelauf                     # or: pip install probelauf
uv run probelauf init --skills
```

`init` creates `.probelauf/`, the folder that holds everything Probelauf owns in your project: the settings, a `baseline` config for your agent, empty folders for tests and conversations, and the adapters to fill in. [Project setup](concepts/09-project-setup.md) describes each file. `--skills` adds two skills for Claude Code, which you use in steps 2 and 4.

## 2. Connect your system

Probelauf talks to your system through two adapters in `.probelauf/probelauf_adapters.py`. The [environment adapter](concepts/03-environment.md) sets your data up before each test and reads it afterwards. The [agent adapter](concepts/04-agent.md) sends your agent a message and returns its reply and tool calls. Let Claude Code write them. Start it in your project and ask:

> Integrate this system with Probelauf.

The `probelauf-integrate` skill reads your code, writes both adapters, a `baseline` config with your agent's prompt and two or three tests, called [scenarios](concepts/02-scenario.md), and runs them until nothing ends in an error. If your system can't be reset or given a fixed date yet, it proposes a small change and asks you first. A [run](concepts/06-run.md) repeats every scenario three times, because your agent doesn't answer the same way every time. To write the adapters yourself, see [Integrating your own system](concepts/11-integrating.md).

```bash
uv run probelauf validate
uv run probelauf run -c baseline
```

You're connected when no attempt ends in `error`. An `error` means that the adapter or the setup has a problem. A `fail` is a finding: your agent did something the scenario doesn't accept.

## 3. Check a change

The scenarios the skill wrote are enough to start, but read them first, in `.probelauf/scenarios/`. Is the message one your users would send, and is what's under `expected` really the right outcome? You decide what counts as correct, not the skill.

Then freeze them as a [benchmark](concepts/07-benchmarks.md), so every run tests the same thing, and run your current agent on it. A released benchmark never changes:

```bash
uv run probelauf release v1
uv run probelauf run -c baseline -b v1
```

Copy `.probelauf/configs/baseline.yaml` to `candidate.yaml`, change the prompt or the model ([what a config holds](concepts/04-agent.md#agent-configs)), and compare:

```bash
uv run probelauf run -c candidate -b v1
uv run probelauf compare baseline@v1 candidate@v1
```

The report lists, scenario by scenario, what the change broke, what it fixed and every tool call the agent should never have made. For an invoicing assistant it looks like this:

![The probelauf compare report: a red box at the top lists a forbidden send_reminder call. The success rate drops from 100% to 97%. The test ambiguous-customer-001 got worse, from 3 of 3 to 2 of 3](/images/quickstart-compare.svg)

[Comparing runs](concepts/08-comparing-runs.md) explains how to read it. To see why a scenario broke, look at its failed attempts:

```bash
uv run probelauf show candidate@v1 <scenario> --failed
```

That's the loop: change something, run, compare. You can stop here. The next two steps are optional and make the benchmark worth more.

## 4. Turn real conversations into tests (optional)

For this you need conversations that users rated, for example with a thumbs up or down. `draft` skips conversations without feedback. It sends the others to the drafter model, so remove personal data first.

Drafting needs two more methods on your environment adapter, `describe()` and `call_tool()`. If they still say `TODO` in the adapter file, ask Claude Code to fill them in first, see [What the environment must provide](concepts/12-drafting.md#what-the-environment-must-provide).

Put the conversations into `.probelauf/traces/`, one JSON file each in [Probelauf's trace format](concepts/12-drafting.md#the-built-in-format), and draft scenarios from them:

```bash
uv run probelauf validate            # checks the format of your conversations
uv run probelauf draft
```

Each draft comes with the evidence behind it and waits for your review ([what to check](concepts/12-drafting.md#review)). Ask Claude Code:

> Let's review the drafts.

The `probelauf-review` skill goes through them with you one by one, explains what each one tests and approves or rejects it once you've decided. Without Claude Code, use `probelauf drafts`, `approve` and `reject`, see [Drafting from traces](concepts/12-drafting.md#review).

Release the approved scenarios as the next benchmark and run your agent on it:

```bash
uv run probelauf release v2
uv run probelauf run -c baseline -b v2
```

## 5. Let Probelauf improve the prompt (optional)

The optimizer learns only from scenarios that fail, and Probelauf keeps some scenarios aside to check the result. Two or three aren't enough for that: `optimize` may even stop because one of the two sets is empty. Have several scenarios for every behaviour you care about first, see [How many scenarios](concepts/14-optimizing.md#how-many-scenarios). Then run it on your newest benchmark:

```bash
uv run probelauf optimize -c baseline -b v2
```

A model reads the failed attempts and rewrites the system prompt and the tool descriptions. Probelauf keeps a proposal only if more scenarios pass, checks it on scenarios the model never saw, and writes the best one to `.probelauf/configs/baseline-optimized.yaml`. Compare it like any other config and adopt it if you like it.

## Next

- [Tutorial](tutorial/index.md): every step on a ready-made invoicing system, from the first scenario to an optimized prompt.
- [Overview](concepts/01-overview.md): how the parts fit together.
- [CLI](concepts/10-cli.md): every command and option.
