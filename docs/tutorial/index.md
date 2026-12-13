# Tutorial

::: info Measured output
The command output in this tutorial is real: part 1 was measured on 2026-12-08, part 2 on 2026-12-09, part 3 on 2026-12-13, all with `google/gemma-4-e4b` in LM Studio. Your model will answer differently, and each page says what to expect.
:::

The [quickstart](../concepts/quickstart.md) shows what Probelauf is good for. This tutorial teaches you how to use it, by doing every step yourself on a small invoicing system that comes with Probelauf.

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
| 1 | [Setup](01-setup.md) | install, `init --example invoicing`, `.env` | what the system under test is |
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
- An OpenAI-compatible model server with a model that can call tools. Locally, [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b` works for everything in this tutorial. A hosted API works too.
- Time, most of it spent waiting for the model. How fast it answers depends on your setup: a model on your own machine is usually much slower than a hosted API. Part 2 uses Claude Code for the skill; without it, you copy the skill's result from the repository.

Each chapter builds on the one before. If you get stuck, the finished projects are in the repository under [`examples/invoicing/`](../../examples/invoicing/README.md) and [`examples/ticketing/`](../../examples/ticketing/README.md).
