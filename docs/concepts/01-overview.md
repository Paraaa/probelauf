# Overview

Probelauf tests an AI agent that works with tools the way you test code: real situations as tests, a right outcome that comes from your own system, several runs instead of one, and a report of what a change broke. This page is a short overview. Each part links to the page with the details.
{.lead}

- [**Run it on your agent**<br>Install, connect your system and run the first tests.](quickstart.md)
- [**Learn it on an example**<br>Every step on a ready-made invoicing system.](../tutorial/index.md)
{.link-cards}

## In short

A tool-using agent is more than a model. Every answer depends on what goes into the model and on the tools it can call:

```mermaid
flowchart LR
  user[/"user message"/]
  prompt[/"system prompt"/]
  tooldesc[/"tool descriptions"/]
  model[/"model and its settings"/]
  agent@{ icon: "lucide:bot", form: "rounded", label: "your agent", pos: "b", h: 48 }
  mcp@{ icon: "lucide:server", form: "rounded", label: "MCP server", pos: "b", h: 48 }
  api@{ icon: "lucide:cloud", form: "rounded", label: "your services", pos: "b", h: 48 }
  data@{ icon: "lucide:database", form: "rounded", label: "your data", pos: "b", h: 48 }
  code[/"their code"/]
  reply(["reply"])
  user --> agent
  prompt --> agent
  tooldesc --> agent
  model --> agent
  agent <-->|"tool calls"| mcp
  mcp <--> api
  api <--> data
  agent --> reply
  agent ~~~ code
  code -.-> mcp
  code -.-> api
  linkStyle 8 stroke-width:0
  classDef input fill:#e5484d24,stroke:#e5484d,stroke-width:2px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef you fill:transparent,stroke:#8e8e93,stroke-width:1.5px,stroke-dasharray:5 4
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class user,prompt,tooldesc,model,code input
  class agent,mcp,api,data part
```

Every red box is an input you can change: the user's message, the wording of the system prompt, a tool description, the model and its temperature, and the code of the MCP server and the services behind it. They depend on each other. A sentence added to the prompt can make the model call a tool it shouldn't. A new model reads the same tool description differently. Trying a few questions by hand tells you little, because the agent answers differently every time and the case that breaks is rarely the one you try. Asking another model whether the answers were good swaps one unreliable judge for another.

Probelauf tests the change instead:

- It keeps **real situations** from your users' conversations as tests. An LLM drafts them, and a person checks and approves each one.
- It knows the **right outcome** because it runs the correct tool calls against your own system, not because a model says so.
- It runs every test **several times** with the old and the new version of your agent, and tells you test by test what the change broke or fixed.
- It can **improve your prompt** on these tests, see [below](#improving-the-prompt).

Probelauf shows you what a change does. You decide whether it ships.

## An example

You change your agent and want to know what that does. Probelauf runs the same tests with both versions and compares them:

```mermaid
flowchart LR
  scenario["<b>scenario</b><br/>Jane's orders, a frozen date, one question"]
  base["<b>baseline</b><br/>the current prompt"]
  cand["<b>candidate</b><br/>the shorter prompt"]
  rb["passes 3 of 3"]
  rc["passes 0 of 3, names ORD-12 too"]
  report["<b>compare</b><br/>broke: this scenario"]
  scenario --> base & cand
  base -->|"3 runs"| rb
  cand -->|"3 runs"| rc
  rb & rc --> report
  classDef input fill:#e5484d24,stroke:#e5484d,stroke-width:2px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef you fill:transparent,stroke:#8e8e93,stroke-width:1.5px,stroke-dasharray:5 4
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class base,cand yours
  class scenario,report probe
```

Here is what that looks like in detail. Take a shop assistant with tools for orders and emails. In Probelauf, one test is called a **scenario**: a YAML file that sets up the data, sends one message and says what must be true afterwards.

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

## Improving the prompt

Probelauf doesn't only tell you what a change broke. Once you have a benchmark, it can **find a better prompt for you**:

```mermaid
flowchart TB
  bench["<b>benchmark</b>"]
  train["<b>training set</b>"]
  test["<b>test set</b><br/>the optimizer never sees it"]
  subgraph round ["every round"]
    direction LR
    failed["failed attempts"]
    propose["<b>optimizer</b><br/>proposes a new prompt"]
    tryit["runs it on the training set, keeps it if more pass"]
    failed --> propose --> tryit
  end
  final["<b>final check</b><br/>best prompt on the test set"]
  config["<b>new config</b><br/>you decide"]
  bench --> train & test
  train --> round
  round --> final
  test --> final
  final --> config
  classDef input fill:#e5484d24,stroke:#e5484d,stroke-width:2px
  classDef yours fill:#ff6b3d24,stroke:#ff6b3d,stroke-width:2px
  classDef probe fill:#5b7fe024,stroke:#5b7fe0,stroke-width:1.5px
  classDef you fill:transparent,stroke:#8e8e93,stroke-width:1.5px,stroke-dasharray:5 4
  classDef part fill:#8e8e9324,stroke:#8e8e93,stroke-width:1.5px
  class bench,train,test,failed,propose,tryit,final probe
  class config you
```

- **It learns from failures.** A model reads the attempts that failed and rewrites the system prompt and the tool descriptions.
- **It keeps only real gains.** A proposal stays only if more scenarios pass and none breaks.
- **It can't overfit unnoticed.** The best proposal is judged on scenarios the optimizer never saw.
- **You decide.** The result is a new agent config next to your old one. Compare it like any other and adopt it if you like it.

```bash
probelauf optimize -c baseline -b v1
```

[Optimizing prompts](14-optimizing.md) explains the loop, the training and test set and the cost.

## How it works

- A **[scenario](02-scenario.md)** fixes the data, the clock and one user message, and says what must be true afterwards. You write it [by hand](13-writing-scenarios.md) or let the drafter propose it [from a trace](12-drafting.md).
- For every scenario Probelauf **resets** your system, **sends** the message to your agent, **snapshots** the data afterwards and **checks** the reply, the tool calls and the data in plain code, see [Checks](05-checks.md). A model only reads facts out of the reply, without seeing the expected values.
- Two small adapters connect Probelauf to [your system](03-environment.md) and [your agent](04-agent.md), see [Integrating your own system](11-integrating.md).
- A **[run](06-run.md)** repeats every scenario k times with one agent config. A **[benchmark](07-benchmarks.md)** is a frozen set of scenarios, so runs on it stay comparable. **[Comparing](08-comparing-runs.md)** two runs shows what broke, what got fixed and what only wobbled.
- The drafter, the optimizer and the model that reads facts run on your installed Claude Code by default. Any LLM behind an OpenAI-compatible endpoint works instead, see [Models and API keys](09-project-setup.md#models-and-api-keys).

## Where to go next

- Want it running on your agent: the [Quickstart](quickstart.md).
- Want to learn it on an example first: the [Tutorial](../tutorial/index.md).
- New to the idea: read the concept pages in order, starting with [Scenario](02-scenario.md). Unsure about a term: [Glossary](glossary.md).
- Have production traces: [Drafting from traces](12-drafting.md).
- Want to plug in your own code or work on Probelauf: [Extending Probelauf](../extending.md).
