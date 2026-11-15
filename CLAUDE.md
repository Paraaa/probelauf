# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository. **Keep this file current:** when a decision, convention or the project status changes, update the relevant section in the same change.

## Project

**Probelauf: trial runs for your agents before they meet real users.**

Probelauf is a regression-testing harness for tool-using LLM agents. It runs an agent against versioned, fixture-seeded scenarios, grades the end state deterministically, and reports per scenario what a change broke or fixed.

- **Scenario** = start state (fixtures + frozen clock) + user goal + expected outcome (`answer_facts`, `state_unchanged` / `end_state`, `tools_forbidden`, `max_steps`).
- **Ground truth** comes from the fixtures and the policy, never from an LLM's opinion or a recorded trace. The only LLM use in grading is fact extraction. Drafting (`probelauf draft`) uses an LLM to propose scenarios, but their expected state is computed by running reference calls, and a person approves each one.
- **Two adapters** connect a system under test: `Environment` (setup, reset, snapshot, teardown of the real local stack) and `AgentUnderTest` (`send` → reply + tool calls). Both are `typing.Protocol`s in `src/probelauf/adapters.py`.
- **Comparison** runs every scenario k times; per scenario a change is *broke*, *fixed* or noise. The gate exits `0` pass, `1` review, `2` block, `3` invalid comparison.
- **Versioning:** released benchmarks are immutable. Each run records three axes: benchmark version, agent config (name + hash), environment version.

Sources of truth:
- [docs/concepts/README.md](docs/concepts/README.md): the documentation of the package as it is (in progress)
- [docs/decisions.md](docs/decisions.md): the design decisions and why, plus what's deferred. Record new decisions there.

## Status

Core v0.1 is complete. The acceptance test passed on 2026-11-08: the gate blocks the degraded config (exit 2) and passes two baseline runs against each other (exit 0); results are in the invoicing README. The package is documented in `docs/concepts/`, built as a VitePress site from `docs/`; keep those pages in sync with the code, and record design decisions in `docs/decisions.md`.

Benchmark creation from traces: the core (B01–B10 in [TASKS.md](TASKS.md)) is implemented on branch `feat/benchmark-creation`: multi-turn scenarios via `user.history` (with tool calls, B28), `TraceSource`, `probelauf draft` with ground truth by execution, validation and file-based review ([docs/concepts/12-drafting.md](docs/concepts/12-drafting.md)). Next: B11–B14. Decisions are under "Benchmark creation" in `docs/decisions.md`.

## Layout

```
src/probelauf/          core library (flat modules, public API re-exported in __init__.py)
tests/                  core tests; tests/fakes.py holds fake adapters
examples/<name>/        one system under test per folder, each its own uv workspace member
  .probelauf/           everything Probelauf owns for that system: probelauf.toml,
                        scenarios/, configs/, benchmarks/ (committed), runs/ (gitignored)
docs/                   VitePress site (config in docs/.vitepress/, own package.json)
docs/concepts/          documentation, one page per concept
docs/decisions.md       design decisions
```

A Probelauf project is a `.probelauf/` folder at the root of the system under test, kept separate from the system's code. `load_project` finds it by searching upwards from the current directory, like git. Relative paths in `probelauf.toml` resolve from `.probelauf/`.

Examples integrate **only** through the public API (`from probelauf import ...`). Example agents must not import `probelauf` at all.

## Commands

```bash
uv sync                         # install core, examples and dev tools
uv run pytest                   # all offline tests (core + examples); e2e is deselected by default
uv run pytest -m e2e -s         # end-to-end tests against the real model from .env
uv run ruff check . && uv run ruff format --check .
uv run probelauf --help

# inside a project (e.g. cd examples/invoicing)
uv run probelauf validate [--env]           # --env: re-run history tool calls against the fixtures
uv run probelauf run -c baseline [-b v1] [-k 3] [--only 'invoice-*']
uv run probelauf runs
uv run probelauf show baseline@draft [SCENARIO]
uv run probelauf release v1
uv run probelauf gate baseline@v1 candidate@v1      # exit 0 pass, 1 review, 2 block, 3 invalid
uv run probelauf draft [--only 'c-00*'] [--limit N]  # draft scenarios from traces into drafts/
uv run probelauf drafts | approve ID | reject ID --reason '...'

# documentation site (inside docs/, needs Node)
npm install && npm run dev      # local preview with hot reload
npm run build                   # static site in docs/.vitepress/dist/, fails on dead links
```

Docs pages are plain Markdown that must read well on GitHub too. Link between pages with relative `.md` paths; new pages go into the sidebar in `docs/.vitepress/config.mts`.

Local model for e2e tests and manual runs: LM Studio at `http://127.0.0.1:1234/v1` with `google/gemma-4-e4b`. The drafter uses its own `PROBELAUF_DRAFTER_*` settings. Settings go in `.env` (gitignored; template in `.env.example`). The CLIs load it via python-dotenv.

## Stack

Python ≥ 3.13, uv (workspace), pydantic v2, Typer, PyYAML, pytest, ruff (line length 100). The examples use the official `mcp` SDK **2.x** (`mcp.server.mcpserver.MCPServer`, `mcp.Client`; FastMCP no longer exists) with SQLite, served over streamable HTTP. The agent uses the OpenAI Chat Completions API with a configurable `base_url`.

## Coding guidelines

### General

- The core is synchronous and runs sequentially. Examples may be async internally but expose sync entry points.
- Keep modules flat and small. Add new public names to `src/probelauf/__init__.py` and `__all__`.
- Full type hints on all public functions, methods and attributes. Use built-in generics (`list[str]`, `X | None`).
- No `from __future__ import annotations`. Import the types you annotate with directly. If that would create an import cycle, restructure the modules or quote the single annotation (`"Scenario"`). Python 3.13 still evaluates annotations eagerly; once the minimum is 3.14 (PEP 649), forward references need no quoting.
- Validate external input (YAML, TOML, fixtures, CLI args) at the boundary, and raise one specific error type per module (`ScenarioError`, `ConfigError`, ...) with a message that names the offending file, field or value.
- Errors in the environment or the harness are never counted as agent failures (`env_error`, `harness_error`).
- Prefer frozen dataclasses or pydantic models with `extra="forbid"` for data. Private helpers are prefixed with `_`.
- No hidden global state; pass paths, connections and configs explicitly.

### Docstrings

Every public module, class, function and method gets a docstring. Use **short Google style**: one summary line; Args/Returns/Raises sections with types; Sphinx roles to cross-reference other objects.

```python
def seed(conn: sqlite3.Connection, fixtures: dict[str, list[dict[str, Any]]]) -> None:
    """Insert fixture rows into the database.

    Rows are inserted in foreign-key order. Call :func:`clear` first for a clean start state.

    Args:
        conn (sqlite3.Connection): Open connection from :func:`connect`.
        fixtures (dict[str, list[dict[str, Any]]]): Table name to rows, as in
            :attr:`probelauf.Scenario.fixtures`.

    Returns:
        None

    Raises:
        SeedError: A table or column is unknown. Raised before any row is inserted.
    """
```

Rules:
- Summary line in imperative mood ("Insert ...", "Return ..."), ending with a period. Add a body only when it says something the signature doesn't.
- `Args:` lists every parameter as `name (type): description.` Leave out `self` and `cls`.
- `Returns:` as `type: description.` Use `Returns: None` only for functions with side effects worth stating; otherwise omit it for `None`. Generators use `Yields:`.
- `Raises:` lists the exceptions a caller should handle.
- Cross-references use Sphinx roles: `:class:`, `:func:`, `:meth:`, `:attr:`, `:data:`, `:exc:`, `:mod:`. Use `~` to show only the last name (`:class:`~probelauf.adapters.AgentTurn``). Inline code uses double backticks (``` ``max_steps`` ```).
- Classes: document the purpose in the class docstring, and fields with an `Attributes:` section (or a docstring directly below the field, as in `adapters.py`).
- Protocol methods describe the contract that implementers must fulfil.
- Private helpers (`_name`) need at most a one-line docstring, and only when their purpose isn't obvious.
- **Exception: MCP tool functions** in the examples. Their docstrings become the tool descriptions the agent reads, so they're part of what gets tested. Keep them plain and realistic, without Args sections or Sphinx roles.
- Test functions don't need docstrings when the name says what they test. Test helpers and fakes (e.g. `tests/fakes.py`) follow the rules above.

### Tests

- pytest. Test files are named uniquely across `tests/` and `examples/*/tests/` (there are no `__init__.py` files).
- Tests that need a real model are marked `@pytest.mark.e2e`. Everything else must run offline.
- Test behaviour through public interfaces; examples test their MCP server through a real MCP client.

### Commits

Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), one task or concern per commit.
