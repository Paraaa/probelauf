![Probelauf](/brand/probelauf-logo.svg){.page-logo .light-only}
![Probelauf](/brand/probelauf-logo-dark.svg){.page-logo .dark-only}

# Overview

This page explains how Probelauf fits together: what a test looks like, what happens when it runs, and what you have to build. If you'd rather see it work first, start with the [quickstart](quickstart.md).

## In short

You change something about your agent: the system prompt, a tool description, the model. Trying a few questions by hand tells you little, because the agent answers differently every time and the case that breaks is rarely the one you try. Asking another model whether the answers were good swaps one unreliable judge for another.

Probelauf tests the change instead:

- It keeps **real situations** from your users' conversations as tests. An LLM drafts them; a person checks and approves each one.
- It knows the **right outcome** because it runs the correct tool calls against your own system, not because a model says so.
- It runs every test **several times** with the old and the new version of your agent, and tells you test by test what the change broke or fixed.

Whether to ship stays your call, now with evidence. Probelauf is built for **tool-using LLM agents**: agents that answer users by calling tools, such as an MCP server in front of a database.

::: info Two example systems
The concept pages use a small online shop as their example: customers, orders, an email outbox. The quickstart and the tutorial use the invoicing system that comes with Probelauf.
:::

## The big picture

In the middle is what you already have: **your agent** calls **your tools** on an MCP server, and they read and write **your data**. Probelauf doesn't change that path. It attaches at two points, the environment adapter and the agent adapter: it sets your data up from a scenario, sends the agent one message, and then looks at the reply, the tool calls and the data afterwards.

```mermaid
flowchart LR
  subgraph create ["Probelauf turns conversations into tests"]
    direction TB
    traces["<b>your production traces</b><br/>Conversations your agent had with real users"]
    drafter["<b>drafter</b><br/>Writes a test from one conversation and works out the correct outcome"]
    review["<b>you review</b><br/>You decide which tests to keep"]
    scenario["<b>scenario</b><br/>One test: starting data, a user message and the correct outcome"]
    traces --> drafter --> review --> scenario
  end
  subgraph yours ["Your system"]
    direction TB
    agent["<b>your agent</b><br/>Answers the user by calling tools"]
    mcp["<b>MCP server</b><br/>Gives the agent its tools"]
    db["<b>your data</b><br/>What the tools read and change"]
    agent <--> mcp <--> db
  end
  subgraph grade ["Probelauf grades and compares"]
    direction TB
    checks["<b>checks</b><br/>Compare what the agent did with the correct outcome"]
    result["<b>repeats</b><br/>Each test runs several times, because the agent varies"]
    compare["<b>compare</b><br/>Shows which tests a change broke or fixed"]
    optimizer["<b>optimizer</b><br/>Rewrites your prompt so more tests pass"]
    checks --> result --> compare
    result --> optimizer
  end
  create ==>|"sets up your data,<br/>sends the user message"| yours
  yours ==>|"what the agent answered,<br/>called and changed"| grade
  grade -.->|"a better prompt,<br/>if you take it"| yours
  classDef sys fill:#fff1ea,stroke:#e0561f,stroke-width:2.5px,color:#172033
  classDef probe fill:#eef3ff,stroke:#4a6fd6,stroke-width:1.5px,color:#172033
  classDef you fill:#ffffff,stroke:#172033,stroke-width:1.5px,stroke-dasharray:5 4,color:#172033
  class agent,mcp,db,traces sys
  class drafter,scenario,checks,result,compare,optimizer probe
  class review you
  style yours fill:#fff8f4,stroke:#e0561f,stroke-width:2px
  style create fill:#f6f8ff,stroke:#4a6fd6
  style grade fill:#f6f8ff,stroke:#4a6fd6
```

Orange is yours, blue is Probelauf, the dashed box is your decision.

The three parts, and where they're explained:

1. **Create scenarios.** A [scenario](02-scenario.md) fixes the data, the clock and one message. Write it by hand ([Writing scenarios](13-writing-scenarios.md)) or let the drafter propose it from a trace ([Drafting from traces](12-drafting.md)). The expected end state comes from running the drafter's reference calls on your system, and you approve each scenario.
2. **Run an attempt.** Two small adapters connect Probelauf to [your system](03-environment.md) and [your agent](04-agent.md). A [run](06-run.md) repeats every scenario k times.
3. **Grade and compare.** [Checks](05-checks.md) are plain code. [Comparing runs](08-comparing-runs.md) tells you what a change broke or fixed, and the [optimizer](14-optimizing.md) can propose a better prompt.

The three model roles, drafter, fact extractor and optimizer, run on your installed Claude Code by default. Any LLM behind an OpenAI-compatible endpoint works instead, and your agent can use any model, see [Project setup](09-project-setup.md#environment-variables-and-env).

## An example

Take a shop assistant with tools for orders and emails. In Probelauf, one test is called a **scenario**: a YAML file that sets up the data, sends one message and says what must be true afterwards.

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

The expected answer follows from the **fixtures**, the data the test starts with, not from anyone's opinion: ORD-18 is the only pending order from last week. ORD-12 is pending too, but older. It's there to catch an agent that ignores the date range.

Now you shorten the system prompt and want to know whether that's safe. You run every scenario three times with the current version of the agent (`baseline`) and three times with the change (`candidate`), and compare the two. `v1` is the frozen set of scenarios both run on, explained [below](#from-one-scenario-to-a-comparison):

```bash
probelauf run -c baseline -b v1 -k 3
probelauf run -c candidate -b v1 -k 3
probelauf compare baseline@v1 candidate@v1
```

![A comparison report: success rate 100% to 33%, a forbidden send_email call in cancel-order-001, unshipped-orders-last-week-001 broke from 3 of 3 to 0 of 3 because the reply also names ORD-12, cancel-order-001 got worse from 3 of 3 to 2 of 3](/images/concept-compare.svg)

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

- Want to see it work first: the [Quickstart](quickstart.md) runs the example and catches a regression.
- New to the idea: read the concept pages in order, starting with [Scenario](02-scenario.md). Unsure about a term: [Glossary](glossary.md).
- Ready to try it on your system: [Integrating your own system](11-integrating.md).
- Have production traces: [Drafting from traces](12-drafting.md).
- Looking for how the code is organised: [Architecture](../architecture.md).
