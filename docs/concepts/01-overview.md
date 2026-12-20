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

The middle row is what you already have: **your agent** calls **your tools** on an MCP server, and they read and write **your system**. Probelauf adds nothing to that path. It sets the system up from a scenario, sends the agent one message, and looks at what happened.

<figure class="concept-map">
<svg viewBox="0 0 1000 625" role="img" aria-label="How Probelauf fits together. Your agent calls your tools on an MCP server, which read and write your system. Probelauf seeds the system from a scenario, sends the scenario's message to the agent, records the transcript and snapshots the end state, and checks both in code. Scenarios are drafted from production traces by Claude Code and approved by you; the expected end state comes from running reference calls on your system. Results over k repeats are compared between configs, and an optimizer can propose a new agent config." style="font-family:var(--vp-font-family-base, sans-serif)"><defs><marker id="pl-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" style="fill:currentColor" fill-opacity="0.7"/></marker></defs><text x="30" y="26" font-size="11" font-weight="700" letter-spacing="0.08em" style="fill:var(--vp-c-brand-1)">1 · CREATE SCENARIOS</text><rect x="30" y="38" width="170" height="50" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="115.0" y="61" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">production traces</text><text x="115.0" y="77" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">conversations with feedback</text><rect x="30" y="120" width="170" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="115.0" y="141" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">drafter</text><text x="115.0" y="157" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-brand-1)">Claude Code</text><text x="115.0" y="171" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">proposes reference calls</text><rect x="30" y="214" width="170" height="50" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="115.0" y="237" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">you review</text><text x="115.0" y="253" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-brand-1)">approve, edit or reject</text><path d="M115,88 L115,120" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="123" y="108" text-anchor="start" font-size="11.5" style="fill:var(--vp-c-text-2)">a turn to test</text><path d="M115,180 L115,214" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="123" y="201" text-anchor="start" font-size="11.5" style="fill:var(--vp-c-text-2)">draft + evidence</text><path d="M200,150 L985,150 L985,322 L950,322" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" stroke-dasharray="5 4" marker-end="url(#pl-arrow)"/><text x="620" y="142" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">reference calls run on your system: the expected end state</text><text x="280" y="248" font-size="11" font-weight="700" letter-spacing="0.08em" style="fill:var(--vp-c-brand-1)">2 · RUN AN ATTEMPT</text><rect x="30" y="300" width="170" height="64" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="115.0" y="323" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">scenario</text><text x="115.0" y="339" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">fixtures · clock · message</text><text x="115.0" y="353" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">expected outcome</text><path d="M115,264 L115,300" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="107" y="286" text-anchor="end" font-size="11.5" style="fill:var(--vp-c-text-2)">approve</text><rect x="280" y="300" width="170" height="64" rx="8" style="fill:var(--vp-c-bg-soft);stroke:var(--vp-c-brand-1)" stroke-width="2" stroke-opacity="1"/><text x="365.0" y="323" text-anchor="middle" font-size="14" font-weight="700" style="fill:currentColor">your agent</text><text x="365.0" y="339" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">prompt + tool descriptions</text><text x="365.0" y="353" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">(agent config)</text><rect x="520" y="300" width="160" height="64" rx="8" style="fill:var(--vp-c-bg-soft);stroke:var(--vp-c-brand-1)" stroke-width="2" stroke-opacity="1"/><text x="600.0" y="330" text-anchor="middle" font-size="14" font-weight="700" style="fill:currentColor">MCP server</text><text x="600.0" y="346" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">your tools</text><rect x="750" y="300" width="200" height="64" rx="8" style="fill:var(--vp-c-bg-soft);stroke:var(--vp-c-brand-1)" stroke-width="2" stroke-opacity="1"/><text x="850.0" y="330" text-anchor="middle" font-size="14" font-weight="700" style="fill:currentColor">your system</text><text x="850.0" y="346" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">database · clock · outbox</text><path d="M180,300 L180,278 L910,278 L910,300" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="740" y="272" text-anchor="end" font-size="11.5" style="fill:var(--vp-c-text-2)">reset · seed fixtures · freeze the clock</text><path d="M200,320 L280,320" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="240" y="313" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">message</text><path d="M450,324 L520,324" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="485" y="317" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">tool calls</text><path d="M520,344 L450,344" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="485" y="358" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">results</text><path d="M680,332 L750,332" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-start="url(#pl-arrow)" marker-end="url(#pl-arrow)"/><text x="715" y="325" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">read · write</text><text x="30" y="474" font-size="11" font-weight="700" letter-spacing="0.08em" style="fill:var(--vp-c-brand-1)">3 · GRADE AND COMPARE</text><rect x="280" y="440" width="170" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="365.0" y="468" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">transcript</text><text x="365.0" y="484" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">reply · tool calls · steps</text><rect x="520" y="440" width="160" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="600.0" y="461" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">checks</text><text x="600.0" y="477" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">plain code; facts read</text><text x="600.0" y="491" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">by Claude Code</text><rect x="750" y="440" width="200" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="850.0" y="468" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">end state</text><text x="850.0" y="484" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">snapshot after the attempt</text><path d="M365,364 L365,440" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="373" y="406" text-anchor="start" font-size="11.5" style="fill:var(--vp-c-text-2)">records</text><path d="M850,364 L850,440" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="858" y="406" text-anchor="start" font-size="11.5" style="fill:var(--vp-c-text-2)">snapshot</text><path d="M450,470 L520,470" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><path d="M750,470 L680,470" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><rect x="280" y="548" width="170" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="365.0" y="569" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">optimizer</text><text x="365.0" y="585" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-brand-1)">Claude Code</text><text x="365.0" y="599" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">proposes a new agent config</text><rect x="520" y="548" width="160" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="600.0" y="576" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">result × k</text><text x="600.0" y="592" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">pass · fail · error</text><rect x="750" y="548" width="200" height="60" rx="8" style="fill:var(--vp-c-bg);stroke:currentColor" stroke-width="1" stroke-opacity="0.45"/><text x="850.0" y="576" text-anchor="middle" font-size="14" font-weight="600" style="fill:currentColor">compare two configs</text><text x="850.0" y="592" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">broke · fixed · noise</text><path d="M600,500 L600,548" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><path d="M680,578 L750,578" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><path d="M520,578 L450,578" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="485" y="571" text-anchor="middle" font-size="11.5" style="fill:var(--vp-c-text-2)">failed</text><path d="M280,578 L250,578 L250,350 L280,350" fill="none" style="stroke:currentColor" stroke-opacity="0.7" stroke-width="1.3" marker-end="url(#pl-arrow)"/><text x="242" y="498" text-anchor="end" font-size="11.5" style="fill:var(--vp-c-text-2)">you adopt it</text></svg>
<figcaption>How Probelauf fits around your agent. Scenarios are drafted from real conversations and approved by you; the expected end state comes from running reference calls on your system. Each attempt is graded in code, repeated k times, and compared between two configs.</figcaption>
</figure>

The three parts, and where they're explained:

1. **Create scenarios.** A [scenario](02-scenario.md) fixes the data, the clock and one message. Write it by hand ([Writing scenarios](13-writing-scenarios.md)) or let the drafter propose it from a trace ([Drafting from traces](12-drafting.md)); you approve each one.
2. **Run an attempt.** Two small adapters connect Probelauf to [your system](03-environment.md) and [your agent](04-agent.md); [Runs](06-run.md) repeats every scenario k times.
3. **Grade and compare.** [Checks](05-checks.md) are plain code; [Comparing runs](08-comparing-runs.md) tells you what a change broke or fixed, and the [optimizer](14-optimizing.md) can propose a better prompt.

The three model roles, drafter, fact extractor and optimizer, run on your installed Claude Code by default. Any LLM behind an OpenAI-compatible endpoint works instead, as does any model for your agent itself; see [Project setup](09-project-setup.md#environment-variables-and-env).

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
