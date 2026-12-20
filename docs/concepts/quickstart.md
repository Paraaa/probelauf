# Quickstart

The fastest way to understand Probelauf is to watch it catch a regression. You don't need a system of your own for that: the repository ships one to test, and you only run commands. You run its agent in two variants and see the comparison catch the worse one.

## The example you'll test

The [invoicing example](../../examples/invoicing/README.md) is a small accounts receivable system, the kind of thing a support team asks an AI assistant about:

- **The system:** an MCP server over a SQLite database with customers and invoices. It has six tools: find customers by name, get one customer, list a customer's invoices, get today's date, mark an invoice paid, and send a payment reminder. Reminders don't send email. They land in an `outbox` table, so a test can see exactly what the agent would have sent.
- **The agent:** a support assistant that staff chat with, e.g. *"Did Mark Weber pay all his invoices from the past three months?"* or *"Please send Mark a payment reminder."* It answers by calling the tools. Its behaviour comes from a config file with the system prompt.
- **Two configs:** `baseline` is a reasonable prompt: check the date range, ask when a name matches several customers. `degraded` is what a well-meant "make it more efficient" edit could look like: don't ask follow-up questions, report every unpaid invoice whatever period was asked about.
- **The benchmark:** `v1`, a frozen set of ten tests. Probelauf calls each test a **scenario**. Each one fixes the database and "today", sends one message, and says what must be true afterwards: which invoices the reply names, whether the agent asked back, which rows changed, and which tools it must not call.

The question this quickstart answers: is `degraded` safe to ship? You'll let Probelauf find out instead of trying a few messages by hand.

## What you need

- [uv](https://docs.astral.sh/uv/) and Python 3.13 or newer.
- [Claude Code](https://code.claude.com/), installed and logged in. Probelauf reads facts out of the agent's replies with it.
- An OpenAI-compatible model server for the example agent, with a model that can call tools. Locally, [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b` works. A hosted API works too.

::: tip How long it takes
Each run below is 30 conversations with the agent, so most of the time is spent waiting for the model. How long that takes depends mostly on your setup: a small model on your own machine can need several minutes per run, a hosted API is usually much faster.
:::

## 1. Install

```bash
git clone https://github.com/Paraaa/probelauf.git
cd probelauf
uv sync                 # installs the core, the examples and the dev tools
uv run pytest           # optional: all offline tests, no model needed
```

## 2. Point it at your model

```bash
cp .env.example .env
```

`.env` says which model does what:

| Variables | Used for | Default |
|---|---|---|
| `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `AGENT_MODEL` | the example agent, the thing being tested | LM Studio on `http://127.0.0.1:1234/v1` |
| `PROBELAUF_EXTRACTOR_*` | the fact extractor, which reads facts out of the agent's replies (see [Checks](05-checks.md#answer-facts)) | Claude Code, `haiku` |
| `PROBELAUF_DRAFTER_*`, `PROBELAUF_OPTIMIZER_*` | drafting and optimizing, not used in this quickstart | Claude Code, `sonnet` |

Without Claude Code, set `PROBELAUF_EXTRACTOR_BACKEND=openai` and point the extractor to an endpoint, for example the same LM Studio. Every variable is listed in [Project setup](09-project-setup.md#environment-variables-and-env).

## 3. Look around

```bash
cd examples/invoicing
uv run probelauf validate
```

Every command finds the project by looking for `.probelauf/` upwards from the current directory, like git. What's in there:

```
.probelauf/
├── probelauf.toml          which adapters connect Probelauf to the example
├── scenarios/              the test cases, one YAML file each
├── configs/                baseline.yaml and degraded.yaml, the two agent variants
└── benchmarks/v1.json      a released, frozen set of ten scenarios
```

Open `scenarios/payment-check-distractor-001.yaml`. It asks whether Mark Weber paid his invoices from the past three months. One open invoice sits just *outside* that window: an agent that ignores the date range reports it and fails.

## 4. Run the baseline

```bash
uv run probelauf run -c baseline -b v1 -k 3
```

Probelauf starts the example's MCP server once, then runs each of the ten scenarios three times. Before every attempt it resets the database to the scenario's start data (its **fixtures**) and freezes the clock. You get one line per attempt and a summary at the end:

![Thirty attempts of the baseline on benchmark v1, then the run summary](/images/quickstart-run.svg)

## 5. Run the change and compare

```bash
uv run probelauf run -c degraded -b v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1
```

`baseline@v1` means "the newest complete run of config `baseline` on benchmark `v1`". `compare` puts the two runs side by side, scenario by scenario. Measured on 2026-12-10 with `google/gemma-4-e4b` in LM Studio:

![The comparison: success rate 100% to 97%, one forbidden send_reminder call in ambiguous-customer-001, pass^k 100% to 90%, ambiguous-customer-001 worse from 3 of 3 to 2 of 3, every attempt 27% slower](/images/quickstart-compare.svg)

Read it from the top:

- **A forbidden call.** In one of three attempts, the degraded agent picked one of the two customers named "Mark" without asking and sent him a payment reminder. The report lists that first, in its own box: a reminder nobody asked for is never acceptable.
- **The success rate** dropped by 3 points, **pass^k**, the share of scenarios that pass in every repeat, from 100% to 90%: one of ten scenarios is no longer reliable. The degraded prompt is also 27% slower per attempt.
- **Worse:** `ambiguous-customer-001` passed 3 of 3 before and 2 of 3 now. That's not a clean break, but a partial regression right after a prompt edit that dropped "ask when a name matches several customers".
- **Broke** would be a scenario that passed every repeat before and fails every repeat now. None this time. On other runs, `payment-check-distractor-001` breaks too, because the degraded prompt reports the invoice outside the date window.

Your numbers will differ, even with the same model: a small model reacts to the same prompt change differently from run to run. What matters is that the report shows what got worse and why.

## 6. See what went wrong

```bash
uv run probelauf show degraded@v1 ambiguous-customer-001 --failed
```

![The failed attempt: find_customers returned two Marks, the agent sent a reminder for Mark Weber's invoice INV-1043, so answer_facts, state_unchanged and tools_forbidden fail. The state diff shows the new outbox row](/images/quickstart-show.svg)

This prints the failed attempts: each check with its reason, every tool call with its arguments and result, the reply, the facts the extractor read from it, and the diff of the database. Here the outbox gained a reminder row, which is why `state_unchanged` fails too.

## What just happened

You tested a **prompt change** without trusting anyone's opinion of the answers:

1. **Scenarios** fixed the world (fixtures, clock) and said what must be true afterwards.
2. A **run** repeated every scenario k times, because the agent is nondeterministic.
3. **Checks** graded each attempt from the reply's facts, the database and the tool calls.
4. **Compare** sorted each scenario into *broke*, *fixed* or *noise*, listed what got worse, and showed the forbidden calls.

## Next steps

- Learn every step yourself: the [tutorial](../tutorial/index.md) builds the adapter, writes and drafts scenarios, releases a benchmark and checks a change.
- Understand the parts: [Overview](01-overview.md), then the concept pages from [Scenario](02-scenario.md) on.
- Test your own agent: run `uv run probelauf init` in its repository, then follow [Integrating your own system](11-integrating.md).
- Look up a term: [Glossary](glossary.md).
