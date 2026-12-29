# Changelog

What changed in each release of Probelauf. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

The first release, planned as 0.1.0.

### Added

- **Scenarios** in YAML: a user message, fixture data, a fixed clock and the checks on the end state, the facts in the answer, forbidden tools and the number of steps. See [Scenario](https://paraaa.github.io/probelauf/concepts/02-scenario).
- **`probelauf run`** runs the agent several times per scenario and checks each attempt. Errors in the environment or the harness count as errors, never as failures of the agent.
- **`probelauf compare`** and **`probelauf table`** show per scenario what broke, what got worse, what got better and what is only noise, with pass rate, tokens and cost.
- **Released benchmarks** with `probelauf release`, pinned by a hash of their scenarios, never change. A scenario that an agent passes by doing nothing can't be released.
- **`probelauf draft`** turns rated conversations into draft scenarios and works out the expected outcome by running the correct calls against your system. A person approves or rejects each draft with `drafts`, `approve` and `reject`. Conversations come in a built-in JSON format or from your own source. See [Drafting from traces](https://paraaa.github.io/probelauf/concepts/12-drafting).
- **`probelauf optimize`** lets a model rewrite the system prompt and the tool descriptions from the failed attempts on a training set. The best proposal is checked on a test set the model never saw and written as a new config for you to adopt. See [Optimizing prompts](https://paraaa.github.io/probelauf/concepts/14-optimizing).
- **Claude Code as the model** for Probelauf's drafter, fact extractor and optimizer, by default. Other models go in `[models]` in `probelauf.toml`.
- **`probelauf init`** sets up a project, with `--example` for one of the two examples and `--skills` for the Claude Code skills. **`probelauf validate`** checks it, and with `--env` also starts your system and checks the adapter's `describe()`.
- **Two examples**, an invoicing and a ticketing assistant, each with an MCP server on SQLite. Install them with `pip install 'probelauf[examples]'`.
- **Skills for Claude Code**: `probelauf-integrate` connects your system to Probelauf, `probelauf-review` goes through the drafts with you.
- **Output** as tables in the terminal, or as JSON with `-f json` for every command.
