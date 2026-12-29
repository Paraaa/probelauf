# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository. Keep it short: what the code or the docs already say doesn't go here. When a convention changes, update this file in the same change.

## Project

Probelauf turns a tool-using LLM agent's service into a benchmark that you run whenever you change the agent. It drafts scenarios from production traces, computes the expected outcome by executing reference calls, and a person approves each scenario (human in the loop). It then runs the agent k times against versioned, fixture-seeded scenarios, grades the end state deterministically, and reports per scenario what a change broke or fixed.

Where to read up:
- [docs/concepts/](docs/concepts/README.md): how the package works. Keep these pages in sync with the code.
- [docs/extending.md](docs/extending.md): extension points and how to work on Probelauf, the entry to the contributor side of the docs. User pages don't link to code internals.
- [docs/architecture.md](docs/architecture.md): modules and data flow.
- [docs/decisions.md](docs/decisions.md): design decisions and why. Record new decisions there.
- [TASKS.md](TASKS.md): the current plan, grouped by module with checkboxes for subtasks; tasks have names, no numbers. [docs/ideas.md](docs/ideas.md): ideas not yet decided.

## Invariants

Don't break these without a recorded decision:

- Ground truth comes from the fixtures, the policy and executed reference calls, never from an LLM's opinion or a recorded trace. The only LLM use in grading is fact extraction.
- An LLM may draft scenarios, but a person approves each one. Run `probelauf approve` or `reject` only after the person has seen that draft and said yes or no to it, never on your own judgment.
- An optimizer may propose prompts, but a person adopts them: `optimize` writes a new config and never overwrites one. The optimizer never sees the test set.
- Errors in the environment or the harness never count as agent failures: an `AttemptError` makes the attempt an `error`, never a `fail`.
- Released benchmarks are immutable.
- Examples integrate only through the public API (`from probelauf import ...`). Example agents don't import `probelauf` at all.

## Layout

```
src/probelauf/          core library, public API re-exported in __init__.py
  core/ project/ running/ comparing/ drafting/ optimizing/   one subpackage per stage, see docs/architecture.md
  cli/                  the probelauf command; the only place that imports rich
tests/                  core tests; tests/fakes.py holds fake adapters
examples/<name>/        one system under test per folder, each its own uv workspace member
  .probelauf/           probelauf.toml, scenarios/, configs/, benchmarks/ (committed), runs/ and optimizations/ (gitignored)
docs/                   VitePress site (config in docs/.vitepress/, own package.json)
skills/<name>/          Claude Code skills for Probelauf users, versioned with the CLI they call
scripts/                release helpers (check-dist.sh), sync-examples.py for the example and skill copies in the package
.github/workflows/      CI and release
```

## Commands

```bash
uv sync                         # install core, examples and dev tools
uv run pytest                   # all offline tests (core + examples); e2e is deselected by default
HYPOTHESIS_PROFILE=ci uv run pytest   # property tests with CI's fixed examples (200 each, derandomized)
uv run pytest -m e2e -s         # end-to-end tests against the real model from .env
uv run --isolated --python 3.14 pytest   # the offline tests on another supported Python
uv run ruff check . && uv run ruff format --check .
uv run ty check                 # type check src, examples and tests

# inside a project (e.g. cd examples/invoicing)
uv run probelauf validate [--env]           # --env: start the environment, call describe(), re-run history tool calls
uv run probelauf run -c baseline [-b v1] [-k 3] [--only 'invoice-*'] [--split train|test]
uv run probelauf runs | show RUN [SCENARIO] | release v1
uv run probelauf compare baseline@v1 candidate@v1 [-f json]
uv run probelauf table RUN RUN [RUN ...]      # one column per config, one row per scenario
uv run probelauf draft [--only 'c-00*'] [--limit N]
uv run probelauf drafts | approve ID | reject ID --reason '...'
uv run probelauf optimize -c baseline -b v1 [--rounds N] [-k N] [--out NAME]   # writes configs/<out>.yaml

# distribution: build, then twine check and a clean install that runs init and validate
uv build --package probelauf -o dist && scripts/check-dist.sh dist
uv run python scripts/sync-examples.py   # after changing an example's system code, traces, .env.example or a skill

# documentation site (inside docs/, needs Node)
npm install && npm run dev      # local preview
npm run build                   # fails on dead links
```

CI (`.github/workflows/ci.yml`) runs the offline checks on Python 3.13 and 3.14, `validate` in every example, the distribution check and the docs build. `docs.yml` publishes the site to GitHub Pages (https://paraaa.github.io/probelauf/) when a push to `main` changes `docs/` or `examples/`. A release is a version bump in `pyproject.toml` and a matching `vX.Y.Z` tag; `release.yml` publishes to TestPyPI, then PyPI, by trusted publishing from the `testpypi` and `pypi` GitHub environments.

The example agent's model settings go in `.env` (gitignored, template in `.env.example`). Probelauf's own models (extractor, drafter, optimizer) are `[models]` in `probelauf.toml` and run on Claude Code by default. `.env` only holds an API key a `[models]` table names with `api_key_env`. Offline tests never start the real `claude` (root `conftest.py`). Local setup for e2e tests: LM Studio at `http://127.0.0.1:1234/v1` with `google/gemma-4-e4b` for the agent, Claude Code for the rest.

## Stack

Python ≥ 3.13, uv workspace, pydantic v2 with pydantic-settings, Typer, PyYAML, pytest, ruff (line length 100), ty. The examples use the official `mcp` SDK **2.x** (`mcp.server.mcpserver.MCPServer`, `mcp.Client`; FastMCP no longer exists) with SQLite over streamable HTTP. The example agent uses the OpenAI Chat Completions API with a configurable `base_url`.

## Coding guidelines

- The core is synchronous and sequential. Examples may be async internally but expose sync entry points.
- Keep modules small, each in the subpackage of its stage (`core`, `project`, `running`, `comparing`, `drafting`, `optimizing`). Subpackage `__init__.py` files hold only a docstring. Module-level constants (limits, names, patterns, prompts) go into the subpackage's `constants.py`, each with a docstring below it; lookup tables of classes (`TypeAdapter`s) stay next to the code. Error classes go into the subpackage's `exceptions.py` (top-level modules use `probelauf/exceptions.py`) and derive from `ProbelaufError`. Add new public names to `src/probelauf/__init__.py` and `__all__`; code outside the core imports only from `probelauf`.
- Full type hints everywhere, with built-in generics (`list[str]`, `X | None`). ty checks `src`, `examples` and `tests` (config in `pyproject.toml`; warnings fail too, and an `Any` must not leak into a typed value) and must pass, like ruff and pytest. Use `cast` or a `# ty: ignore[rule]` only where the data really is unknown, e.g. right after parsing YAML or JSON, or for a deliberately wrong argument in a test. `# type: ignore` doesn't count.
- No `from __future__ import annotations`. Import annotated types directly; on an import cycle, restructure or quote the single annotation (`"Scenario"`).
- Validate external input (YAML, TOML, fixtures, CLI args) at the boundary. Each module raises its own error types (`ScenarioError`, `ConfigError`, ...) from its subpackage's `exceptions.py`, whose message names the offending file, field or value. The CLI prints any `ProbelaufError` as one line.
- Command output: each command's result is one output model of its stage; the CLI prints it as JSON (`-f json`) or renders it in `cli/render.py`. Stages never print; `run` and `draft` report events to a listener. Tests check models, events and JSON, not screen text.
- Data models derive from `probelauf._model.Model` (pydantic, `extra="forbid"`, frozen); a model that must be mutable says why. Plain frozen dataclasses are fine for results that are never parsed. Private helpers start with `_`.
- Give structured data a model instead of passing `dict[str, Any]` around. Open JSON (fixture rows, tool arguments and results) uses the aliases `Row`, `Fixtures`, `Snapshot` and `ToolArgs` at the public API, and `pydantic.JsonValue` in code that walks it.
- No hidden global state; pass paths, connections and configs explicitly.

### Docstrings

Every public module, class, function and method gets a short Google-style docstring:

```python
def seed(conn: sqlite3.Connection, fixtures: dict[str, list[dict[str, Any]]]) -> None:
    """Insert fixture rows into the database.

    Rows are inserted in foreign-key order. Call :func:`clear` first for a clean start state.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
        fixtures (dict[str, list[dict[str, Any]]]): Table name to rows.

    Raises:
        SeedError: A table or column is unknown. Raised before any row is inserted.
    """
```

- Summary line in imperative mood, ending with a period. A body only when it says more than the signature.
- `Args:` as `name (type): description.` for every parameter except `self`/`cls`. `Returns:` as `type: description.`, left out for `None` unless the side effect is worth stating. Generators use `Yields:`. `Raises:` lists what a caller should handle.
- Cross-references with Sphinx roles (`:class:`, `:func:`, `:meth:`, `:attr:`, `:exc:`, `:mod:`; `~` for the short name). Inline code in double backticks.
- Class fields in an `Attributes:` section or a docstring below the field. Protocol methods describe the contract for implementers.
- Private helpers: at most one line. Test functions: none needed when the name says it. Test helpers and fakes follow the rules.
- **Exception: MCP tool functions** in the examples. Their docstrings are the tool descriptions the agent reads, so they're part of what is tested: plain and realistic, no Args sections, no Sphinx roles.

### Tests

- pytest. Test file names are unique across `tests/` and `examples/*/tests/` (no `__init__.py`).
- Tests that need a real model are marked `@pytest.mark.e2e`; everything else runs offline.
- Test behaviour through public interfaces; examples test their MCP server through a real MCP client.
- Rules the rest of Probelauf relies on get a property test with Hypothesis in `tests/test_properties_<stage>.py`, with strategies for valid objects in `tests/strategies.py`. A case Hypothesis found stays as an `@example`. Profiles are in `tests/conftest.py`: `dev` by default, `ci` in CI.

### Docs

Markdown for VitePress. Containers like `::: warning` are fine, diagrams are Mermaid blocks (drawn in the browser by `.vitepress/theme/mermaid.ts` on the site, and by GitHub). Link between pages with relative `.md` paths, and add new pages to the sidebar in `docs/.vitepress/config.mts`.

No semicolons and no middle dots (`·`) in documentation text: use a full stop, a comma or "and" instead.

### Commits and pull requests

Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), one concern per commit. A change users notice gets a line under `## [Unreleased]` in `CHANGELOG.md` (Keep a Changelog, shown on the site as `docs/changelog.md`). A release turns that heading into `## [X.Y.Z] - YYYY-MM-DD`.

Work happens on a branch in its own git worktree, never directly on `main`; changes reach `main` through a pull request, so CI checks them first and the site is rebuilt only when a change is merged.
