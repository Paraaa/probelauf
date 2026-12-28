# Probelauf documentation

Every page of the documentation, with the question it answers. New here? Start with the [quickstart](../quickstart.md) on your own agent, or with the [tutorial](../tutorial/index.md) on a ready-made example.

| Page | The question it answers |
|---|---|
| [Quickstart](../quickstart.md) | How do I get Probelauf running on my own agent, fast? |
| [Overview](01-overview.md) | What does Probelauf do, how does the loop work, and what are the parts? |
| [Tutorial](../tutorial/index.md) | How do I learn every part of Probelauf, step by step? |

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

## Guides

| Page | The question it answers |
|---|---|
| [Integrating your own system](11-integrating.md) | What do you have to build to test your own agent? |
| [Writing good scenarios](13-writing-scenarios.md) | What makes a scenario catch real mistakes? |
| [Drafting from traces](12-drafting.md) | How do production conversations become reviewed scenarios? |
| [Optimizing prompts](14-optimizing.md) | How do you let a model improve the prompts, without fooling yourself? |

## Reference

| Page | The question it answers |
|---|---|
| [Project setup](09-project-setup.md) | Where do scenarios, configs and settings live? |
| [CLI](10-cli.md) | Which commands and options exist, and how do you handle cases like a changed scenario? |
| [Errors](errors.md) | What does this error mean, and what caused it? |
| [Glossary](glossary.md) | What does this term mean? |
| [References](../references.md) | Which papers does the documentation cite? |
| [Changelog](../changelog.md) | What changed in each release? |

For a language model, the whole documentation is also available as plain Markdown: [`llms.txt`](https://paraaa.github.io/probelauf/llms.txt) lists every page, [`llms-full.txt`](https://paraaa.github.io/probelauf/llms-full.txt) holds all of them in one file.
