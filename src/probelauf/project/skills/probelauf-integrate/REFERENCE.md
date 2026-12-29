# Adapter contract

The protocols live in `probelauf` (`Environment`, `AgentUnderTest`); `probelauf init` writes templates that implement them. The full explanation is in the Probelauf documentation: *Environment*, *Agent* and *Integrating your own system*.

## Environment

```python
class Environment:
    def version(self) -> str: ...                # e.g. the git sha of the system's code
    def setup(self) -> None: ...                 # start servers, once per run
    def reset(self, scenario: Scenario) -> None: ...
    def mcp_servers(self) -> list[McpServer]: ...  # McpServer(name, url), valid after setup
    def snapshot(self) -> Snapshot: ...          # {table: [row, ...]}
    def teardown(self) -> None: ...              # safe to call more than once
```

`reset` runs before every attempt and must leave the system exactly in the scenario's start state:

| Need | Typical implementation |
|---|---|
| Start | If the system has no helper to start it in the background: a subprocess on a free port, with its own database and side-effect settings in its environment; wait until the port accepts connections, and put the end of its log into the error if it doesn't. |
| Empty and seed | Truncate the tables, insert `scenario.fixtures` (table name to rows) in foreign-key order. Reject unknown tables or columns with a clear error. |
| Frozen clock | Set every source of "now" from `scenario.clock` (an aware datetime): an env var, a clock table, or a setting the server reads per request. |
| Captured side effects | Emails, payments and external calls go to an `outbox` table instead of out; `snapshot` includes it, so `end_state` and `state_unchanged` see them. |
| No stale caches | The running server must see the reset, e.g. no connection-level or in-memory caches across requests. |

`snapshot` returns plain JSON values. Leave out what changes on every run (generated ids, real timestamps), or `state_unchanged` fails for no reason.

`version` changes when the system's behaviour can change: hash or git sha of the system's code, not of tests or docs.

Optional, for drafting from traces and scenarios with tool calls in the history: `describe()` (tools and tables) and `call_tool(name, args)` (`DraftingEnvironment`). `probelauf validate --env` always starts the environment and calls `describe()`; without the two methods it warns, or reports an error if a history has tool calls. If you don't implement them, delete their stubs from the generated adapter: a stub that raises counts as an error. The invoicing example in the Probelauf repository implements both.

Optional, for drafting when tools return joined views instead of table rows: `fixtures_from_calls(calls) -> Fixtures | None` (`FixtureBuilder`). It gets every recorded call before the turn under test and returns complete rows by table: ids taken from other calls or invented stably, foreign keys filled, no columns that aren't in the table. Return `None` to let Probelauf guess; `guess_fixtures(calls, tables)` handles tools that do return rows. The ticketing example in the Probelauf repository implements it.

## Agent

```python
class Agent:
    def send(
        self,
        message: str,
        mcp_servers: list[McpServer],
        max_steps: int,
        history: list[HistoryMessage],
    ) -> AgentTurn: ...
```

- **Fresh context every call.** Nothing carries over between attempts.
- **History first.** `history` alternates user and assistant messages, oldest first. An assistant message may carry `tool_calls` (`name`, `args`, `result`, `error`), made before its text: pass them as calls the agent made and results it got, in the agent's own format.
- **Step budget.** At most `max_steps` tool calls; then let the model answer without tools.
- **Return everything.** `AgentTurn(reply=..., tool_calls=[ToolCall(name=..., args=..., result=..., error=...)], usage=...)`, every call in order, failed ones with `error`. An exception becomes an `error` (`AgentError`), never a `fail`.
- **Usage, optional.** `Usage(input_tokens=..., output_tokens=..., model_calls=..., model="...")` summed over the turn; `compare` then shows tokens per attempt.

`make_agent(config)` gets the parsed YAML of `.probelauf/configs/<name>.yaml`. Probelauf doesn't load `.env` into the environment: the agent reads its own endpoint and key, e.g. with pydantic-settings from `.env`.

## `probelauf.toml`

```toml
[adapters]
environment = "my_package.probelauf_adapters:make_environment"
agent = "my_package.probelauf_adapters:make_agent"

[run]
k = 3
max_steps_default = 10
```

A module inside `.probelauf/` can be referenced by its bare name (`probelauf_adapters:make_environment`).

## Scenario checklist

- `id` in kebab-case, `version: 1`, `clock` with a timezone.
- `user.opening_message` as a real user would write it, and `user.goal`.
- Fixtures: only the rows the case needs, plus at least one distractor that a careless agent would pick up (a record just outside a date range, a second customer with a similar name).
- `expected`: `state_unchanged: true` for read-only cases, `end_state` predicates for changes, `tools_forbidden` for tools that must not be called, `answer_facts` for facts the reply must state, `max_steps` a little above what the correct path needs.
