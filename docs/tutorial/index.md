# Tutorial

::: info Measured output
The command output in this tutorial is real. It was measured in December 2026 with `google/gemma-4-e4b` in LM Studio, also as drafter, extractor and optimizer. Today the setup runs those three on Claude Code, so your drafts and proposals will usually be better than the ones shown. Run ids, timings and the agent's wording will differ in your runs.
:::

This tutorial teaches you how to use Probelauf, by doing every step yourself on a small invoicing system that comes with it. To get Probelauf running on your own agent right away instead, see the [quickstart](../concepts/quickstart.md).

## What you build

You start with a working system: an MCP server for customers and invoices, a support agent that uses it, and a folder of recorded conversations. Probelauf knows nothing about it yet. By the end of part 1 you have:

- an adapter that lets Probelauf reset the system, look at its data and talk to the agent,
- two scenarios you wrote by hand and more drafted from the recorded conversations, each one reviewed by you,
- a released benchmark, and
- a report that shows what a prompt change you made broke.

Part 2 does the integration again on a helpdesk that wasn't built to be tested, this time with the integration skill. You check what it wrote, and teach the adapter to draft from tool results that aren't table rows.

Part 3 goes back to the invoicing project of part 1 and lets a model repair the prompt that chapter 7 made worse, measured on scenarios it learns from and judged on one it never sees.

## Part 1: Probelauf on the invoicing example

| # | Chapter | You do | You learn |
|---|---|---|---|
| 1 | [Set up the example environment](01-setup.md) | install, `init --example invoicing`, the agent's `.env` | what the system under test is |
| 2 | [Connect the system](02-connect.md) | `probelauf.toml`, the adapter, `validate` | environment, agent, reset and snapshot |
| 3 | [A first scenario](03-first-scenario.md) | write two scenarios, `run --only`, `show` | fixtures, clock, checks, distractors |
| 4 | [Repeats and noise](04-repeats-and-noise.md) | `run -k 5`, read success rate and pass^k | why one run proves nothing |
| 5 | [Scenarios from traces](05-drafting.md) | `draft`, `drafts`, `approve`, `reject` | reference calls, ground truth by execution, review |
| 6 | [Release a benchmark](06-release.md) | `release v1`, bump a version | immutable benchmarks |
| 7 | [Check a change](07-check-a-change.md) | write a worse config, `compare`, `show --failed` | broke, worse, fixed, noise |

## Part 2: integrate a system

| # | Chapter | You do | You learn |
|---|---|---|---|
| 8 | [Integrate the ticketing example](08-integrate.md) | let the skill write the adapters, check them, `run`, `show` | reset and snapshot without test hooks, extractor slips |
| 9 | [Draft from the helpdesk's chats](09-draft-ticketing.md) | `fixtures_from_calls`, `draft`, fix and approve drafts | fixtures from joined views, drafts that are too strict |

## Part 3: improve the agent

| # | Chapter | You do | You learn |
|---|---|---|---|
| 10 | [Let a model improve the prompt](10-optimize.md) | `optimize` the degraded config of part 1, read the report, `table` | training and test set, why a gain must hold on scenarios the optimizer never saw |

## What you need

- Python 3.13 or newer, and [uv](https://docs.astral.sh/uv/) or pip.
- [Claude Code](https://code.claude.com/), installed and logged in. Probelauf uses it for its own models: the drafter, the fact extractor and the optimizer. The calls count toward your plan's limits. Part 2 also uses it for the integration skill.
- An OpenAI-compatible model server for the example agent, with a model that can call tools. Locally, [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b` works. A hosted API works too.
- Time, most of it spent waiting for the agent's model. How fast it answers depends on your setup: a model on your own machine is usually much slower than a hosted API.

Without Claude Code, point Probelauf's models to an OpenAI-compatible endpoint instead, for example the same LM Studio, see [Project setup](../concepts/09-project-setup.md#models-and-api-keys).

Each chapter builds on the one before. If you get stuck, the finished projects are in the repository under [`examples/invoicing/`](../../examples/invoicing/README.md) and [`examples/ticketing/`](../../examples/ticketing/README.md).
