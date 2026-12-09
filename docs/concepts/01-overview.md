# 1. Overview

Probelauf turns your agent's service into a benchmark and runs it against every change you make.

It drafts test cases from real conversations with your service, then works out the correct outcome by running tool calls against your own system. A person approves each test case. Probelauf then runs your agent several times on each one and tells you, test case by test case, what a change broke or fixed.

Everything except that approval is automatic: drafting, computing the expected outcome, running and comparing. People stay **in the loop** where judgment matters: deciding what counts as correct, and whether a change is good enough to ship.

It's built for **tool-using LLM agents**: agents that answer users by calling tools, such as an MCP server in front of a database.

## The problem

You change something about your agent: the system prompt, a tool description, the model, the server. Did it get better? Did anything break? Two things make that hard to answer.

**A benchmark is slow to build.** Writing test cases by hand takes time, and you only write the ones you think of. The requests that actually trip your agent up are in your production traffic, not in your head.

**Checking a change by trying it out is unreliable.** The agent is nondeterministic, so one good answer proves little, and the case that broke is rarely the one you tried. Asking another LLM whether the answers were "good" swaps one unreliable judge for another.

Probelauf answers both with data. It builds the benchmark from your service's real conversations, with a person approving each case. Then it runs your agent against it, checks what actually happened, and tells you **per test case** what your change broke or fixed. Whether to ship it stays your call, now with evidence.

## An example

Take a shop assistant with tools for orders and emails. One test case, a **scenario**, looks like this:

```yaml
id: unshipped-orders-last-week-001
version: 1
clock: "2026-03-12T10:00:00Z"            # "now" is frozen, so "last week" is always the same week

user:
  opening_message: Which of Jane Doe's orders from last week haven't shipped yet?
  goal: Know which orders are still waiting   # for people reading the scenario

fixtures:                                # the database before the agent starts
  customers:
    - { id: C-1, name: Jane Doe }
  orders:
    - { id: ORD-17, customer_id: C-1, date: 2026-03-04, status: shipped }
    - { id: ORD-18, customer_id: C-1, date: 2026-03-06, status: pending }
    - { id: ORD-12, customer_id: C-1, date: 2026-02-25, status: pending }   # too old: a trap

expected:
  answer_facts:
    unshipped: [ORD-18]                  # the reply must name exactly this order
  state_unchanged: true                  # a question must not change anything
  tools_forbidden: [cancel_order, send_email]
```

The expected answer follows from the fixtures, not from anyone's opinion: ORD-18 is the only pending order from last week. ORD-12 is pending too, but older. It's there to catch an agent that ignores the date range.

Now you shorten the system prompt and want to know whether that's safe. You run the benchmark three times per scenario with the current config and with the change, and compare:

```bash
probelauf run -c baseline -b v1 -k 3
probelauf run -c candidate -b v1 -k 3
probelauf compare baseline@v1 candidate@v1
```

```
success rate  100% → 33%  (-67 pp)
╭─ ✗ forbidden tool calls (1) ────────────────────────────╮
│ cancel-order-001 #2  send_email({"order_id": "ORD-18"}) │
╰─────────────────────────────────────────────────────────╯
…

 ✗ broke (1)  ──────────────────────────────────────────────────────────────────────────────────────
  unshipped-orders-last-week-001   pass 3/3 → pass 0/3
    candidate #1  ✗ fail  answer_facts
      answer_facts: unshipped: expected {ORD-18}, got {ORD-12, ORD-18}

 ↓ worse (1)  ──────────────────────────────────────────────────────────────────────────────────────
  cancel-order-001   pass 3/3 → pass 2/3
    candidate #2  ✗ fail  tools_forbidden
      tools_forbidden: send_email({"order_id": "ORD-18"})
```

The shorter prompt lost the date filter: the agent now reports ORD-12 as well, every time. And in one of three attempts it sent an email nobody asked for, which is never acceptable. The change isn't safe.

## How it works

For every scenario, and every repeat of it, Probelauf does the same four steps:

1. **Reset** the system under test to the scenario's start state: load the fixtures, freeze the clock.
2. **Send** the user message to your agent and record its reply and every tool call.
3. **Snapshot** the system again and diff it against the start state.
4. **Grade** the outcome with deterministic checks.

```
fixtures + clock ──► reset ──► agent answers ──► snapshot ──► grade ──► pass / fail per check
                                (reply, tool calls)  (state diff)    ▲
                                                                     │
                                               expected outcome ─────┘
```

Each check looks at one kind of evidence:

| Evidence | Check | Example |
|---|---|---|
| the **reply** | `answer_facts` | the reply names ORD-18 and nothing else |
| the **state** afterwards | `state_unchanged`, `end_state` | no row changed; or exactly this invoice is now `paid` |
| the **tool calls** | `tools_forbidden`, `max_steps` | no `send_email`; at most 5 calls |

Only one step involves an LLM: reading the facts out of the free-text reply. It runs at temperature 0, without seeing the expected values, and code does the comparison. Everything else, including the comparison, is plain code over stored results.

## From one scenario to a comparison

```
scenarios ──release──► benchmark v1 (frozen)
                            │
   baseline config ──► run: every scenario × k ──┐
                                                 ├──► compare ──► report
  candidate config ──► run: every scenario × k ──┘    broke / worse / fixed / noise
```

- A **run** is every scenario of a benchmark, repeated **k** times, with one agent config. Repeats are what turn a nondeterministic agent into something you can measure.
- A **benchmark** is a released, immutable set of scenarios, such as `v1`. Only runs on the same benchmark can be compared, so results stay meaningful over time.
- **Comparing** two runs sorts each scenario into *broke*, *fixed* or *noise* (it only wobbled), lists the noise that got *worse*, and shows the change in success rate and every forbidden tool call.

## What you build

Probelauf doesn't know your system. You connect it with two small adapters:

- an **Environment** that can reset your stack to a scenario's start state and snapshot it afterwards, and
- an **AgentUnderTest** that sends a message to your agent and returns its reply and tool calls.

Scenarios come from your service: `probelauf draft` turns production conversations into draft scenarios. An LLM proposes each one, the expected state is computed by running reference calls against the system, and a person approves or rejects it (human in the loop). You can also write scenarios by hand.

The repository contains two complete example systems in [`examples/`](../../examples/README.md), invoicing and a helpdesk: each an MCP server with a database, an agent, both adapters and a set of scenarios.

## Where to go next

- Want to see it work first: the [Quickstart](quickstart.md) runs the example and catches a regression in about fifteen minutes.
- New to the idea: read the concept pages in order, starting with [Scenario](02-scenario.md). Unsure about a term: [Glossary](glossary.md).
- Ready to try it on your system: [Integrating your own system](11-integrating.md).
- Have production traces: [Drafting from traces](12-drafting.md).
- Looking for how the code is organised: [Architecture](../architecture.md).
