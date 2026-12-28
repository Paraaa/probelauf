# Extending Probelauf

The rest of this site is about using Probelauf on your agent. This part is about Probelauf itself: where to plug in your own code, how the code is organised, and how to work on it.

## Plug in your own code

These hooks need no change to Probelauf. You name a factory in `probelauf.toml`, and Probelauf calls it.

| You want | You write | See |
|---|---|---|
| traces in your own format | a `TraceSource`, named in `[adapters] traces` | [Drafting from traces](concepts/12-drafting.md#traces) |
| fixtures from tool results that aren't table rows | `fixtures_from_calls` on your environment | [Drafting from traces](concepts/12-drafting.md#what-the-environment-must-provide) |
| another optimizer | an `Optimizer`, named in `[optimize] optimizer` | [Optimizing prompts](concepts/14-optimizing.md#your-own-optimizer) |
| your own optimization loop | a loop around the `Evaluator` | [Optimizing prompts](concepts/14-optimizing.md#your-own-optimizer) |
| another model for drafting, extracting or optimizing | a `[models]` table, any OpenAI-compatible endpoint | [Models and API keys](concepts/09-project-setup.md#models-and-api-keys) |

Everything you import comes from `probelauf` itself, never from a subpackage. That's the public API, listed in `probelauf.__all__`.

## How Probelauf is built

- [Architecture](architecture.md): the modules, how data flows between them, and which code is behind each concept page.
- [Decisions](decisions.md): why it's built this way, and what was tried and rejected.
- [Ideas](ideas.md): what might come next. Nothing there is decided.

A few rules hold everywhere, and a change that breaks one needs a recorded decision first:

- The expected outcome comes from the fixtures, the policy and executed reference calls, never from a model's opinion. The only model in the checks reads facts.
- A model may draft scenarios and propose prompts, but a person approves each scenario and adopts each prompt.
- A failure of the environment or of Probelauf is an `error`, never a `fail` of the agent.
- Released benchmarks never change.

## Working on Probelauf

You need [uv](https://docs.astral.sh/uv/), Python 3.13 or newer, and Node for the documentation site.

```bash
git clone https://github.com/Paraaa/probelauf.git && cd probelauf
uv sync                                  # core, examples and dev tools
uv run pytest                            # all offline tests, they never call a model
uv run ruff check . && uv run ruff format --check .
uv run ty check                          # types of src, examples and tests
uv run pytest -m e2e -s                  # end to end, with a real model (Claude Code, LM Studio)

cd docs && npm install && npm run dev    # the documentation site
```

**How a change gets in.** Work on a branch, open a pull request, and let CI run the checks above on Python 3.13 and 3.14, `validate` in every example, the distribution check and the documentation build. Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), one concern each. A change users notice gets a line under `[Unreleased]` in [the changelog](changelog.md), in the same pull request.

**Code.** Full type hints, Google-style docstrings, a model (`probelauf._model.Model`) instead of a dict for structured data, errors that derive from `ProbelaufError` and name the file, field or value at fault. Behaviour is tested through the public API. Rules the rest relies on get a property test with Hypothesis.

**Documentation.** Every change to behaviour updates its concept page in the same pull request. Diagrams are Mermaid blocks. No semicolons and no middle dots in the text.

**Examples.** `examples/` holds the two example systems. After changing their code, their traces, `.env.example` or a skill in `skills/`, run `uv run python scripts/sync-examples.py`, which copies them into the package for `probelauf init`.

The full set of conventions, the commands and the project layout are in [`CLAUDE.md`](../CLAUDE.md), written for people and coding agents alike. The current plan is in [`TASKS.md`](../TASKS.md).
