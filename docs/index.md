---
layout: home

hero:
  name: Probelauf
  text: Trial runs for your agents before they meet real users.
  image:
    light: /brand/probelauf-icon.svg
    dark: /brand/probelauf-icon-dark.svg
    alt: Probelauf
  tagline: Turn your agent's service into a benchmark. Probelauf drafts test cases from real conversations, a person approves each one, and every change gets a per-scenario report of what it broke or fixed.
  actions:
    - theme: brand
      text: Get started
      link: /concepts/01-overview
    - theme: alt
      text: Quickstart
      link: /concepts/quickstart
    - theme: alt
      text: Tutorial
      link: /tutorial/
    - theme: alt
      text: Integrate your system
      link: /concepts/11-integrating

features:
  - title: Ground truth from data
    details: Verdicts come from the end state, the tool calls and the facts in the reply. The only LLM in grading extracts facts; code compares them.
  - title: Broke, fixed or noise
    details: Every scenario runs k times. The comparison tells a real regression from flakiness and shows what got worse.
  - title: Versioned benchmarks
    details: Released benchmarks are immutable. Each run records benchmark, agent config and environment version, so results stay comparable.
  - title: Benchmarks from your service
    details: probelauf draft turns production conversations into scenarios. Expected state is computed by running reference calls. Human in the loop, a person approves each one.
---

## You changed the prompt. What broke?

A tool-using agent fails in ways a few manual tries don't show. It picks the wrong one of two customers named Mark, lists an invoice outside the date range the user asked about, or sends an email nobody asked for, and only in one of three attempts. Asking another LLM whether the answers look good swaps one unreliable judge for another.

Probelauf answers with data from your own system:

1. **Scenarios from your traffic.** `probelauf draft` turns rated production conversations into draft scenarios. A person approves each one.
2. **Ground truth by execution.** The expected end state is computed by running reference calls against your real stack, seeded with fixtures and a frozen clock.
3. **Repeated runs.** Every scenario runs k times, so a single bad roll isn't a regression and a flaky one doesn't hide.
4. **A per-scenario report.** `compare` says what broke, what got worse, what was fixed, and every forbidden tool call.

## What you get

A prompt edit that "makes the agent more efficient", on the tutorial's invoicing system (real run, `google/gemma-4-e4b`, 2026-12-08):

```
success    100% → 80% (-20 pp)
forbidden  none

                baseline  candidate
pass^k            100.0%      60.0%
tokens/attempt     1,962      2,277  +16%
time/attempt        13.0       16.9  +30%

worse (2)
  ask-for-customer-clarification-001   pass 3/3 → pass 2/3
    candidate #3  fail  answer_facts
      answer_facts: asked_which_customer: expected true, got false
  payment-check-distractor-001   pass 3/3 → pass 1/3
    candidate #1  fail  answer_facts
      answer_facts: unpaid: expected {INV-1043}, got {INV-1022, INV-1043}
```

Two scenarios that were reliable no longer are, and the "efficient" prompt costs 16% more tokens. Every line traces back to a check on the reply, the end state or the tool calls, and `probelauf show` opens the transcripts behind it. [Tutorial chapter 7](tutorial/07-check-a-change.md) walks through this report.

## What it isn't

- **Not an LLM judge.** The only model in grading extracts facts from the reply; code compares them with the expected values.
- **Not a simulator.** Your agent talks to your real MCP servers and database, reset to a known state before every attempt.
- **Not a CI gate.** `compare` informs; you decide whether a change ships.

## Start here

- [Quickstart](concepts/quickstart.md): run the bundled example and catch a regression in about fifteen minutes.
- [Tutorial](tutorial/index.md): connect a system, write and draft scenarios, release a benchmark, check a change.
- [Integrating your own system](concepts/11-integrating.md): two adapters, or let the `probelauf-integrate` skill write them.
