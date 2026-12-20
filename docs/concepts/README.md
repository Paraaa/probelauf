# Probelauf documentation

Probelauf turns real conversations with your agent into tests. You change the prompt, the tools or the model, run the tests, and see what broke. New here? Read the [overview](01-overview.md) for how it fits together, start on your own agent with the [quickstart](quickstart.md) or learn it on an example with the [tutorial](../tutorial/index.md), then look up each concept when you need it. To plug in your own code or work on Probelauf itself, see [Extending Probelauf](../extending.md).

| Page | The question it answers |
|---|---|
| [Quickstart](quickstart.md) | How do I get Probelauf running on my own agent, fast? |
| [Overview](01-overview.md) | What does Probelauf do, how does the loop work, and what are the parts? |
| [Tutorial](../tutorial/index.md) | How do I learn every part of Probelauf, step by step? |
| [Glossary](glossary.md) | What does this term mean? |
| [Errors](errors.md) | What does this error mean, and what caused it? |
| [References](../references.md) | Which papers does the documentation cite? |

## Concepts

| Page | The question it answers |
|---|---|
| [Scenario](02-scenario.md) | What is a test case, and what's in it? |
| [Environment](03-environment.md) | What is the system under test, and why must it be resettable? |
| [Agent](04-agent.md) | What does Probelauf need from your agent? |
| [Checks](05-checks.md) | How is one attempt judged as pass or fail? |
| [Run](06-run.md) | What happens when you run scenarios, and what gets stored? |
| [Benchmarks and versioning](07-benchmarks.md) | How do results stay comparable over time? |
| [Comparing runs](08-comparing-runs.md) | How do you tell what a change broke or fixed? |

## Using it

| Page | The question it answers |
|---|---|
| [Project setup](09-project-setup.md) | Where do scenarios, configs and settings live? |
| [CLI](10-cli.md) | Which commands exist, and what's the day-to-day workflow? |
| [Integrating your own system](11-integrating.md) | What do you have to build to test your own agent? |
| [Drafting from traces](12-drafting.md) | How do production conversations become reviewed scenarios? |
| [Writing good scenarios](13-writing-scenarios.md) | What makes a scenario catch real mistakes? |
| [Optimizing prompts](14-optimizing.md) | How do you let a model improve the prompts, without fooling yourself? |

For a language model, the whole documentation is also available as plain Markdown: [`llms.txt`](https://paraaa.github.io/probelauf/llms.txt) lists every page, [`llms-full.txt`](https://paraaa.github.io/probelauf/llms-full.txt) holds all of them in one file.
