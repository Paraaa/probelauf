![Probelauf](/brand/probelauf-logo.svg){.page-logo .light-only}
![Probelauf](/brand/probelauf-logo-dark.svg){.page-logo .dark-only}

# Overview

This page explains how Probelauf fits together. To get it running on your agent right away, see the [quickstart](quickstart.md). To learn it on an example, follow the [tutorial](../tutorial/index.md).

## In short

You change something about your agent: the system prompt, a tool description, the model. Trying a few questions by hand tells you little, because the agent answers differently every time and the case that breaks is rarely the one you try. Asking another model whether the answers were good swaps one unreliable judge for another.

Probelauf tests the change instead:

- It keeps **real situations** from your users' conversations as tests. An LLM drafts them, and a person checks and approves each one.
- It knows the **right outcome** because it runs the correct tool calls against your own system, not because a model says so.
- It runs every test **several times** with the old and the new version of your agent, and tells you test by test what the change broke or fixed.
- It can **improve your prompt** on these tests: a model rewrites the system prompt and the tool descriptions, and Probelauf keeps a proposal only if it passes more tests, including tests it never saw.

Whether to ship stays your call, now with evidence. Probelauf is built for **tool-using LLM agents**: agents that answer users by calling tools, such as an MCP server in front of a database.

::: info Two example systems
The concept pages use a small online shop as their example: customers, orders, an email outbox. The tutorial uses the invoicing system that comes with Probelauf.
:::

## The big picture

In the middle is what you already have: **your agent** calls **your tools** on an MCP server, and they read and write **your data**. Probelauf doesn't change that path. It connects through two small adapters that you write: one sets up your data before each test and reads it afterwards, the other sends your agent a message and returns its reply and tool calls.

```mermaid
flowchart TB
  subgraph create ["Probelauf turns conversations into tests"]
    direction LR
    traces["<b>your traces</b><br/>real conversations"]
    drafter["<b>drafter</b><br/>writes a test and works out the right outcome"]
    review["<b>you review</b><br/>keep or drop each test"]
    benchmark["<b>benchmark</b><br/>the approved tests, frozen"]
    traces --> drafter --> review --> benchmark
  end
  subgraph yours ["Your system"]
    direction LR
    agent["<b>your agent</b><br/>answers by calling tools"]
    mcp["<b>MCP server</b><br/>your tools"]
    db["<b>your data</b><br/>what the tools read and change"]
    agent <--> mcp <--> db
  end
  subgraph grade ["Probelauf compares and improves"]
    direction LR
    checks["<b>checks</b><br/>did the agent do the right thing?"]
    compare["<b>compare</b><br/>what a change broke or fixed"]
    optimizer["<b>optimizer</b><br/>proposes a better prompt for your agent"]
    checks --> compare
    checks --> optimizer
  end
  create ==>|"set up the data, send the message"| yours
  yours ==>|"reply, tool calls, data afterwards"| grade
  classDef sys fill:#fff1ea,stroke:#e0561f,stroke-width:2px,color:#172033
  classDef probe fill:#eef3ff,stroke:#4a6fd6,stroke-width:1.5px,color:#172033
  classDef you fill:#ffffff,stroke:#172033,stroke-width:1.5px,stroke-dasharray:5 4,color:#172033
  class agent,mcp,db,traces sys
  class drafter,benchmark,checks,compare,optimizer probe
  class review you
  style yours fill:#fff8f4,stroke:#e0561f,stroke-width:2px,color:#172033
  style create fill:#f6f8ff,stroke:#4a6fd6,color:#172033
  style grade fill:#f6f8ff,stroke:#4a6fd6,color:#172033
  linkStyle default stroke:#7c8799,stroke-width:1.5px
```

Orange is yours, blue is Probelauf, the dashed box is your decision. The drafter and the optimizer, and the model that reads facts out of replies, run on your installed Claude Code by default. Any LLM behind an OpenAI-compatible endpoint works instead, see [Project setup](09-project-setup.md#models-and-api-keys).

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

Now you shorten the system prompt and want to know whether that's safe. Each version of your agent is an [agent config](04-agent.md#agent-configs), a YAML file in `.probelauf/configs/`. The current one is `baseline`, the shorter one `candidate`:

::: code-group

```yaml [configs/baseline.yaml]
model: gpt-5.1
system_prompt: |
  You are the support assistant of an online shop. Answer questions about
  customers and their orders with the tools.
  When a question names a period such as "last week", only count orders
  from that period.
  Never cancel an order or send an email unless the customer asks for it.
```

```yaml [configs/candidate.yaml]
model: gpt-5.1
system_prompt: |
  You are the support assistant of an online shop. Use the tools and
  answer briefly.
```

:::

You run every scenario three times with each config and compare the two. `v1` is the benchmark both run on, the frozen set of scenarios explained [below](#how-it-works):

```bash
probelauf run -c baseline -b v1 -k 3
probelauf run -c candidate -b v1 -k 3
probelauf compare baseline@v1 candidate@v1
```

![A comparison report: success rate 100% to 33%, a forbidden send_email call in cancel-order-001, unshipped-orders-last-week-001 broke from 3 of 3 to 0 of 3 because the reply also names ORD-12, cancel-order-001 got worse from 3 of 3 to 2 of 3](/images/concept-compare.svg)

The shorter prompt lost two rules. Without the one about periods, the agent now reports ORD-12 as well, every time. Without the one about emails, it sent an email nobody asked for in one of three attempts, which is never acceptable. The change isn't safe.

## How it works

For every scenario, and every repeat of it, Probelauf does the same four steps:

1. **Reset** your system to the scenario's start state: load the fixtures, freeze the clock.
2. **Send** the user message to your agent and record its reply and every tool call.
3. **Snapshot** the system again and diff it against the start state.
4. **Check** the outcome against the expected one, in plain code.

Each check looks at one kind of evidence:

| Evidence | Check | Example |
|---|---|---|
| the **reply** | `answer_facts` | the reply names ORD-18 and nothing else |
| the **state** afterwards | `state_unchanged`, `end_state` | no row changed, or exactly this invoice is now `paid` |
| the **tool calls** | `tools_forbidden`, `max_steps` | no `send_email`, at most 5 calls |

Only one step involves an LLM: reading the facts out of the free-text reply. It runs at temperature 0, without seeing the expected values, and code does the comparison. Everything else, including the comparison, is plain code over stored results.

A **run** repeats every scenario of a benchmark k times with one agent config. A **benchmark** is a released, frozen set of scenarios such as `v1`, and only runs on the same benchmark can be compared. **Comparing** two runs sorts each scenario into *broke*, *fixed* or *noise* (it only wobbled), lists the noise that got *worse*, and shows every forbidden tool call.

## Improving the prompt

Once you have a benchmark, Probelauf can look for a better prompt for you:

```bash
probelauf optimize -c baseline -b v1
```

A model reads the attempts that failed and proposes a new system prompt and new tool descriptions. Probelauf runs the proposal on part of the benchmark and keeps it only if more scenarios pass and none breaks. At the end it measures the best proposal on the scenarios the optimizer never saw, so a prompt that only fits the training scenarios doesn't fool you. The result is a new agent config next to your old one, and you decide whether to adopt it. [Optimizing prompts](14-optimizing.md) explains the loop.

## Where to go next

- Want it running on your agent: the [Quickstart](quickstart.md).
- Want to learn it on an example first: the [Tutorial](../tutorial/index.md).
- New to the idea: read the concept pages in order, starting with [Scenario](02-scenario.md). Unsure about a term: [Glossary](glossary.md).
- Writing the adapters by hand: [Integrating your own system](11-integrating.md). Two complete example systems are in [`examples/`](../../examples/README.md).
- Have production traces: [Drafting from traces](12-drafting.md).
- Want a better prompt: [Optimizing prompts](14-optimizing.md).
- Looking for how the code is organised: [Architecture](../architecture.md).
