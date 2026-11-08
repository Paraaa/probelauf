# 03 — Adapter protocols and wiring

**Goal:** Define the interfaces a system under test implements, and how Probelauf finds them.

**Depends on:** 02

## Scope

### `src/probelauf/adapters.py`

```python
@dataclass
class McpServer:
    name: str
    url: str                     # streamable HTTP endpoint

@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    result: Any                  # JSON-serializable
    error: str | None = None

@dataclass
class AgentTurn:
    reply: str
    tool_calls: list[ToolCall]
    # steps = len(tool_calls)

class AgentUnderTest(Protocol):
    def send(self, message: str, mcp_servers: list[McpServer], max_steps: int) -> AgentTurn:
        """One full conversation: a fresh context, the tool loop until a final reply, or max_steps tool calls."""

class Environment(Protocol):
    def version(self) -> str: ...                    # free-form: git sha, tag, schema hash
    def setup(self) -> None: ...                     # start servers once per run
    def reset(self, scenario: Scenario) -> None: ... # clear state, seed fixtures, freeze clock
    def mcp_servers(self) -> list[McpServer]: ...
    def snapshot(self) -> dict[str, list[dict[str, Any]]]: ...  # table -> rows, volatile fields excluded
    def teardown(self) -> None: ...
```

Export these from `probelauf/__init__.py`, together with `Scenario`.

### `src/probelauf/config.py`

- `load_project(path=".") -> Project`: finds `.probelauf/probelauf.toml` (searching parent directories) and parses it. Relative paths resolve from `.probelauf/`.
  ```toml
  [adapters]
  environment = "pkg.module:make_environment"
  agent       = "pkg.module:make_agent"

  [run]
  k = 3
  max_steps_default = 10
  scenarios_dir = "scenarios"     # default
  configs_dir   = "configs"       # default
  ```
- `import_factory("module:function")`: raises a clear error if the module or attribute is missing.
- `load_agent_config(project, name) -> AgentConfig(name, data: dict, sha256)`, read from `.probelauf/configs/<name>.yaml`.
- `Project.make_environment()` / `Project.make_agent(config)`

### `tests/fakes.py`

- `FakeEnvironment`: an in-memory dict DB with a configurable clock.
- `FakeAgent`: scripted behaviour, `send` returns a preset `AgentTurn` per opening message and can mutate the fake env.

All later core tests use these fakes.

## Out of scope

Multi-turn `send`, async APIs, environment pinning.

## Done when

- The fakes satisfy the protocols (checked with a type checker or `isinstance` against `runtime_checkable`).
- `import_factory` error cases are tested.
- Loading a sample `.probelauf/probelauf.toml` and a config, including its hash, is tested.
