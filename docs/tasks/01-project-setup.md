# 01 — Project setup

**Goal:** A proper installable package with a uv workspace, tooling and an empty CLI.

**Depends on:** –

## Scope

- Switch to `src/` layout:
  - `src/probelauf/__init__.py` with `__version__` (the public API exports get added by later tasks)
  - `src/probelauf/cli.py` with an empty Typer `app` that has a `--version` option
- Delete `main.py`.
- `pyproject.toml`:
  - `description`: "Trial runs for your agents before they meet real users."
  - dependencies: `pydantic`, `pyyaml`, `typer`, `openai`, `python-dotenv`. Replace the `dotenv` shim package.
  - script: `probelauf = "probelauf.cli:app"`
  - dev group: `pytest`, `ruff`
  - `[tool.uv.workspace] members = ["examples/*"]`
  - ruff config with line length 100 and rules `E,F,I,UP,B`
- `.gitignore`: add `**/.probelauf/runs/` and `.env`.
- `.env.example` with documented variables:
  ```
  # Agent under test (example agents)
  OPENAI_BASE_URL=http://localhost:11434/v1
  OPENAI_API_KEY=local
  AGENT_MODEL=

  # Probelauf fact extractor
  PROBELAUF_EXTRACTOR_BASE_URL=http://localhost:11434/v1
  PROBELAUF_EXTRACTOR_API_KEY=local
  PROBELAUF_EXTRACTOR_MODEL=
  ```
- `examples/README.md`:
  - what an example is: a self-contained system under test with its own MCP server, agent and Probelauf adapters
  - list of examples (invoicing: planned)
  - "Adding an example" checklist: workspace member, README, adapters, and `.probelauf/` with `probelauf.toml`, `scenarios/`, `configs/`
- `tests/test_smoke.py`: imports `probelauf` and checks `__version__`.
- `README.md`: one paragraph with links to the concept and tasks docs.

## Out of scope

CI and publishing to PyPI.

## Done when

- `uv sync` succeeds.
- `uv run probelauf --version` prints the version.
- `uv run pytest` passes.
- `uv run ruff check` is clean.
