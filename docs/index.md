---
layout: home

hero:
  name: Probelauf
  text: Test your agent before your users do.
  image:
    light: /brand/probelauf-icon.svg
    dark: /brand/probelauf-icon-dark.svg
    alt: Probelauf
  tagline: Probelauf turns real conversations into tests. Change the prompt, the tools or the model, run the tests, and see what broke.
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
    details: A test passes when the result is right in your system,, not when an answer sounds good.
  - icon: { src: /icons/repeat.svg, width: 32, height: 32 }
    title: Repeated, not lucky
    details: Every test runs several times, so one lucky or unlucky answer can't fool you.
  - icon: { src: /icons/compare.svg, width: 32, height: 32 }
    title: Shows what broke
    details: Compare two versions of your agent test by test, and see what broke, what got worse and what got better.
---

## A story you may know

Imagine you work on an invoicing system. Your support team chats with an AI assistant that looks up customers and invoices, marks invoices as paid and sends payment reminders.

A colleague edits the assistant's prompt to make it "more efficient": act directly, don't ask follow-up questions. You try a few questions by hand, the answers look fine, and the change goes live.

What nobody tried: *"Please send Mark a payment reminder"*, when two customers are called Mark. The old prompt asked which one was meant. The new one usually still does, but now and then it just picks one. A few manual tries won't show that, and asking another AI whether the answers look good won't either.

## The same change, tested with Probelauf

Probelauf has turned that kind of request into a test: two customers called Mark, one message, and the right result written down, here that the assistant asks which Mark. It runs every test several times with the old prompt and with the new one, then compares the two (real run with `google/gemma-4-e4b`, 2026-12-09, on the invoicing example from the [tutorial](tutorial/index.md)):

![The probelauf compare report: success rate 100% to 93%, no forbidden tool calls, pass^k 100% to 80%, one test worse: ask-customer-clarification-001 from 3 of 3 to 2 of 3, because the assistant didn't ask which customer was meant](/images/compare.svg)

The test that always passed now fails once in three tries: the assistant picked a Mark instead of asking. The "efficient" prompt also made it 19% slower. Every line comes from a check you can open with `probelauf show`, and [tutorial chapter 7](tutorial/07-check-a-change.md) walks through the report.

## How it works

1. **Real situations.** `probelauf draft` turns rated conversations from your service into test cases. You review and approve each one.
2. **A known right answer.** Each test starts from fixed data and a fixed date. Probelauf works out the right result by running the correct steps against your system, not by asking a model.
3. **Several tries.** Every test runs several times, so one lucky or unlucky answer doesn't decide.
4. **A clear report.** `probelauf compare` shows what broke, what got worse and what got better, and every action the assistant should never have taken.

## What it isn't

- **Not an AI judge.** A model only reads facts out of the agent's answer; plain code compares them with the right ones.
- **Not a simulation.** Your agent works with your real tools and database, reset to the same state before every try.
- **Not a gatekeeper.** Probelauf shows you what changed; you decide whether to ship.

## Start here

- [Quickstart](concepts/quickstart.md): watch Probelauf catch a bad prompt change on a ready-made example, in about fifteen minutes.
- [Tutorial](tutorial/index.md): learn every step on that example, from the first test to comparing two versions.
- [Integrating your own system](concepts/11-integrating.md): connect your own agent, by hand or with the `probelauf-integrate` skill for Claude Code.
