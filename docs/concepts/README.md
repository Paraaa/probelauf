# Probelauf documentation

Probelauf turns a tool-using LLM agent's service into a benchmark that you run whenever you change the agent: it drafts test cases from real conversations, a person approves each one (human in the loop), and every change gets a per-scenario report of what it broke or fixed. Start with the overview for the big picture and the quickstart to see it run, then read about each concept, then how to use it on your own system. How the code is organised is in [architecture.md](../architecture.md), the reasons behind the design are in [decisions.md](../decisions.md).

| # | Page | The question it answers |
|---|---|---|
| 1 | [Overview](01-overview.md) | What does Probelauf do, how does the loop work, and what are the parts? |
| | [Quickstart](quickstart.md) | How do I see it catch a regression, using the bundled example? |
| | [Tutorial](../tutorial/index.md) | How do I learn every part of Probelauf, step by step? |
| | [Glossary](glossary.md) | What does this term mean? |
| | [Errors](errors.md) | What does this error mean, and what caused it? |
| | [References](../references.md) | Which papers does the documentation cite? |

## Concepts

| # | Page | The question it answers |
|---|---|---|
| 2 | [Scenario](02-scenario.md) | What is a test case, and what's in it? |
| 3 | [Environment](03-environment.md) | What is the system under test, and why must it be resettable? |
| 4 | [Agent](04-agent.md) | What does Probelauf need from your agent? |
| 5 | [Checks](05-checks.md) | How is one attempt judged as pass or fail? |
| 6 | [Run](06-run.md) | What happens when you run scenarios, and what gets stored? |
| 7 | [Benchmarks and versioning](07-benchmarks.md) | How do results stay comparable over time? |
| 8 | [Comparing runs](08-comparing-runs.md) | How do you tell what a change broke or fixed? |

## Using it

| # | Page | The question it answers |
|---|---|---|
| 9 | [Project setup](09-project-setup.md) | Where do scenarios, configs and settings live? |
| 10 | [CLI](10-cli.md) | Which commands exist, and what's the day-to-day workflow? |
| 11 | [Integrating your own system](11-integrating.md) | What do you have to build to test your own agent? |
| 12 | [Drafting from traces](12-drafting.md) | How do production conversations become reviewed scenarios? |
| 13 | [Writing good scenarios](13-writing-scenarios.md) | What makes a scenario catch real mistakes? |
| 14 | [Optimizing prompts](14-optimizing.md) | How do you let a model improve the prompts, without fooling yourself? |

