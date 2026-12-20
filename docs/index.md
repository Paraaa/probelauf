---
layout: home

hero:
  name: Probelauf
  text: Test your agent before your users do.
  image:
    light: /brand/probelauf-icon.svg
    dark: /brand/probelauf-icon-dark.svg
    alt: Probelauf
  tagline: Probelauf turns real conversations into tests. Change the prompt, the tools or the model and see what broke, or let Probelauf find a better prompt for you.
  actions:
    - theme: brand
      text: Get started
      link: /concepts/quickstart
    - theme: alt
      text: How it works
      link: /concepts/01-overview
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
    details: A test passes when the result is right in your system, not when an answer sounds good.
  - icon: { src: /icons/compare.svg, width: 32, height: 32 }
    title: Shows what broke
    details: Every test runs several times. Compare two versions of your agent test by test, and see what broke, what got worse and what got better.
  - icon: { src: /icons/improve.svg, width: 32, height: 32 }
    title: Finds a better prompt
    details: A model rewrites your prompt and tool descriptions from the failed tests. Probelauf keeps a proposal only if it passes more tests, including ones it never saw.
---

## A story you may know

Imagine you work on an invoicing system. Your support team chats with an AI assistant that looks up customers and invoices, marks invoices as paid and sends payment reminders.

One day a colleague tweaks the assistant's prompt to make it "more efficient": act right away, don't ask follow-up questions. You try a few questions by hand, every answer looks fine, and the change goes live.

Nobody tried this one: *"Please send Mark a payment reminder."* There are two customers called Mark. The old assistant asked which one was meant. The new one usually still asks, but now and then it simply picks one, and the reminder goes to the wrong customer.

## The same change, tested with Probelauf

Probelauf keeps exactly this request as a test: two customers called Mark, one message, and the right outcome written down, namely that the assistant asks which Mark is meant and sends nothing. It runs each of its tests three times with the old prompt and three times with the new one, and compares the results:

![The probelauf compare report: a red box at the top lists a forbidden send_reminder call. The success rate drops from 100% to 97%. The test ambiguous-customer-001 got worse, from 3 of 3 to 2 of 3](/images/quickstart-compare.svg)

The red box at the top is the mistake: in one of three tries, the new prompt sent a reminder nobody asked for. Further down, the same test is listed as **worse**: it passed 3 of 3 times before, and 2 of 3 times now. Your colleague's change isn't safe to ship, and you found out before a customer did.

*A real run with `google/gemma-4-e4b` on 2026-12-10, on the invoicing example that comes with Probelauf. The [quickstart](concepts/quickstart.md) runs it on your machine.*

## How it works

1. **Real situations.** `probelauf draft` turns rated conversations from your service into test cases. You review and approve each one.
2. **A known right answer.** Each test starts from fixed data and a fixed date. Probelauf works out the right result by running the correct steps against your system, not by asking a model.
3. **Several tries.** Every test runs several times, so one lucky or unlucky answer doesn't decide.
4. **A clear report.** `probelauf compare` shows what broke, what got worse and what got better, and every action the assistant should never have taken.
5. **A better prompt.** `probelauf optimize` lets a model rewrite the prompt and the tool descriptions from the failed tests. Probelauf keeps a proposal only if more tests pass, checks it on tests the model never saw, and writes it as a new config for you to adopt.

## What it isn't

- **Not an AI judge.** A model only reads facts out of the agent's answer, and plain code compares them with the right ones.
- **Not a simulation.** Your agent works with your real tools and database, reset to the same state before every try.
- **Not a gatekeeper.** Probelauf shows you what changed, and you decide whether to ship. The same goes for a prompt the optimizer proposes.

## Start here

- [Quickstart](concepts/quickstart.md): watch Probelauf catch a bad prompt change on a ready-made example.
- [Tutorial](tutorial/index.md): learn every step on that example, from the first test to comparing two versions.
- [Integrating your own system](concepts/11-integrating.md): connect your own agent, by hand or with the `probelauf-integrate` skill for Claude Code.
- [Optimizing prompts](concepts/14-optimizing.md): let Probelauf find a better prompt on your benchmark.
