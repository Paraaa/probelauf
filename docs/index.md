---
layout: home

hero:
  name: Probelauf
  text: Trial runs for your agents before they meet real users.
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
