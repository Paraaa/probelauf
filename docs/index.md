---
layout: home

hero:
  name: Probelauf
  text: Trial runs for your agents before they meet real users.
  image:
    light: /brand/probelauf-icon.svg
    dark: /brand/probelauf-icon-dark.svg
    alt: Probelauf
  tagline: See what a change to your AI agent breaks before your users do. Probelauf turns real conversations into tests, runs them on every change, and shows you test by test what got worse.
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
  - icon: { src: /icons/real-chats.svg, width: 32, height: 32 }
    title: Tests from real conversations
    details: Probelauf turns your users' chats into test cases. You check and approve every one.
  - icon: { src: /icons/data.svg, width: 32, height: 32 }
    title: Checked against your data
    details: A test passes when the result is right in your system, not when an answer sounds good. No AI grading AI.
  - icon: { src: /icons/repeat.svg, width: 32, height: 32 }
    title: Repeated, not lucky
    details: Every test runs several times, so one lucky or unlucky answer can't fool you.
  - icon: { src: /icons/compare.svg, width: 32, height: 32 }
    title: Shows what broke
    details: Compare two versions of your agent test by test, and see what broke, what got worse and what got better.
---

## You changed the prompt. What broke?

AI agents fail in ways a few quick tries don't show. One picks the wrong one of two customers called Mark. Another lists an invoice from outside the dates you asked about, or sends an email nobody wanted, but only once in three tries. And asking another AI whether the answers look good just swaps one unreliable judge for another.

Probelauf tests your agent with facts from your own system:

1. **Real situations.** `probelauf draft` turns rated conversations from your service into test cases. You approve each one.
2. **A known right answer.** Each test starts from fixed data and a fixed date. Probelauf works out the right result by running the correct steps against your system, not by asking a model.
3. **Several tries.** Every test runs several times, so chance doesn't decide.
4. **A clear report.** `probelauf compare` shows what broke, what got worse and what got better, and every action the agent should never have taken.

## What you get

Someone edits the prompt to make the agent "more efficient". This is what Probelauf reports on the tutorial's invoicing system (real run, `google/gemma-4-e4b`, 2026-12-09):

![The probelauf compare report: success rate 100% to 93%, no forbidden tool calls, pass^k 100% to 80%, one scenario worse: ask-customer-clarification-001 from 3 of 3 to 2 of 3, because the agent didn't ask which customer was meant](/images/compare.svg)

One test that always passed now fails once in three tries: the agent picked one of two customers called Mark instead of asking which one was meant. The "efficient" prompt also made the agent 19% slower. Every line comes from a check you can open with `probelauf show`. [Tutorial chapter 7](tutorial/07-check-a-change.md) walks through this report.

## What it isn't

- **Not an AI judge.** A model only reads facts out of the agent's answer; plain code compares them with the right ones.
- **Not a simulation.** Your agent works with your real tools and database, reset to the same state before every try.
- **Not a gatekeeper.** Probelauf shows you what changed; you decide whether to ship.

## Start here

- [Quickstart](concepts/quickstart.md): watch Probelauf catch a bad prompt change on a ready-made example, in about fifteen minutes.
- [Tutorial](tutorial/index.md): learn every step on that example, from the first test to comparing two versions.
- [Integrating your own system](concepts/11-integrating.md): connect your own agent, by hand or with the `probelauf-integrate` skill for Claude Code.
