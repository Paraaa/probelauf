---
layout: home

hero:
  name: Probelauf
  text: Trial runs for your agents before they meet real users.
  tagline: Regression tests for tool-using LLM agents. Fixture-seeded scenarios, deterministic grading, and a per-scenario report of what a change broke or fixed.
  actions:
    - theme: brand
      text: Get started
      link: /concepts/01-overview
    - theme: alt
      text: Quickstart
      link: /concepts/quickstart
    - theme: alt
      text: Integrate your system
      link: /concepts/11-integrating

features:
  - title: Ground truth from data
    details: Verdicts come from the end state, the tool calls and the facts in the reply. The only LLM in grading extracts facts; code compares them.
  - title: Broke, fixed or noise
    details: Every scenario runs k times. The comparison tells a real regression from flakiness, and the gate gives CI an exit code.
  - title: Versioned benchmarks
    details: Released benchmarks are immutable. Each run records benchmark, agent config and environment version, so results stay comparable.
  - title: Scenarios from traces
    details: probelauf draft turns production conversations into scenarios. Expected state is computed by running reference calls, and a person approves each one.
---
