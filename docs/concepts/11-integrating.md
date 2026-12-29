# Integrating your own system

What you need to build to test your own agent with Probelauf, step by step. For a complete, working reference of every step, see [`examples/`](../../examples/README.md).

To start, install Probelauf in your system's repository (`uv add probelauf` or `pip install probelauf`) and run `uv run probelauf init`. It creates `.probelauf/` with `probelauf.toml`, a `baseline` config, empty `scenarios/` and `traces/` folders and `probelauf_adapters.py`, the two adapters with every part to fill in marked `TODO`. The steps below fill them in.

## Claude Code skills

Probelauf comes with two skills for Claude Code. `probelauf init --skills` installs both into `.claude/skills/`. Then you ask Claude Code in plain words:

| You ask | Skill | What Claude Code does |
|---|---|---|
| "Integrate this system with Probelauf." | [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md) | Follows the steps on this page: reads your code, writes both adapters, a `baseline` config and two or three scenarios, and runs `validate` and a first run until nothing fails with an error. |
| "Let's review the drafts." | [`probelauf-review`](../../skills/probelauf-review/SKILL.md) | Goes through the drafts with you one by one, explains what each scenario checks and points out doubtful expectations. It edits a draft when you ask, and approves or rejects it once you've decided, see [Review](12-drafting.md#review). |

You stay in charge of what becomes a test: Claude runs `approve` or `reject` only after your decision, and never `release`.

To update the skills after upgrading Probelauf, run `probelauf init --skills` again. In a project that already has `.probelauf/`, it only replaces the skills.

## Checklist

1. **Make your system controllable.** Reset and seed the data, freeze the clock, capture side effects.
2. **Write the environment adapter:** six methods.
3. **Write the agent adapter:** one method.
4. **Create `.probelauf/`** with `probelauf.toml` and a baseline config.
5. **Write scenarios**, starting with a few, each with distractors.
6. **Validate and do draft runs** until the baseline behaves as you expect.

From there it's the everyday loop of release, run and compare, see [Check a change](../quickstart.md#_3-check-a-change) in the quickstart.

## 1. Make your system controllable

::: warning Never connect production data
`reset()` deletes everything your system has stored, before every attempt. Connect the adapter only to a copy that exists for testing, and have it refuse anything else.
:::

This is usually the real work, and it pays off beyond Probelauf. Your local stack needs four things:

- **Reset and seed:** empty the data store and load a scenario's fixtures.
- **A frozen clock:** every "now" in the system can be set from outside.
- **Captured side effects:** emails, payments and third-party calls land in an outbox instead of going out.
- **Resets the running server sees:** no state cached across requests.

[Environment](03-environment.md#typical-implementations) explains why each one matters and how it's usually built.

## 2. The environment adapter

```python
from probelauf import McpServer, Scenario, Snapshot


class MyEnvironment:
    def version(self) -> str:
        """Version of the system's code, e.g. a git commit. Ignore .probelauf/."""

    def setup(self) -> None:
        """Start servers and create an empty database. Called once per run."""

    def reset(self, scenario: Scenario) -> None:
        """Clear all state, seed scenario.fixtures, freeze the clock at scenario.clock."""

    def mcp_servers(self) -> list[McpServer]:
        return [McpServer("my-system", f"http://127.0.0.1:{self.port}/mcp")]

    def snapshot(self) -> Snapshot:
        """{table: [rows]}, sorted, without volatile fields. Flatten nested fields
        you want end_state to check."""

    def teardown(self) -> None:
        """Stop servers, clean up. Must be safe to call twice."""


def make_environment() -> MyEnvironment:
    return MyEnvironment()
```

There's no base class: any class with these methods works (they're `typing.Protocol`s). You can subclass `probelauf.Environment` explicitly to get type checking at the class definition.

Tips:

- Start the server once in `setup()` and reset only the data in `reset()`. It's much faster.
- Reject unknown tables and columns in your seeder. A typo in a fixture should fail loudly, not be silently ignored.
- Wait in `setup()` until the server accepts connections, and fail with its log if it doesn't come up.

See [Environment](03-environment.md).

## 3. The agent adapter

```python
from typing import Any

from probelauf import AgentTurn, HistoryMessage, McpServer, ToolCall


class MyAgent:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def send(self, message: str, mcp_servers: list[McpServer], max_steps: int,
             history: list[HistoryMessage]) -> AgentTurn:
        # Convert the history, including each message's tool_calls, to your agent's own
        # message format. See the invoicing example for the OpenAI chat format.
        earlier = my_agent.to_messages(history)
        reply, steps = my_agent.answer(message, history=earlier, server_url=mcp_servers[0].url,
                                       max_tool_calls=max_steps, **self.config)
        return AgentTurn(
            reply=reply,
            tool_calls=[
                ToolCall(name=s.name, args=s.args, result=s.result, error=s.error) for s in steps
            ],
        )


def make_agent(config: dict[str, Any]) -> MyAgent:
    return MyAgent(config)
```

`my_agent` stands for your own agent code. It needs to:

- take the server URL and the earlier messages from the caller,
- stop after `max_steps` tool calls,
- start from a fresh context on every call, and
- report every tool call it made.

See [Agent](04-agent.md).

## 4. Create `.probelauf/`

`probelauf init` creates this layout. If you wrote your adapters in your own package, point `probelauf.toml` at them instead of `probelauf_adapters.py`.

```
.probelauf/
├── probelauf.toml
├── configs/baseline.yaml
└── scenarios/
```

```toml
[adapters]
environment = "my_package.probelauf_adapter:make_environment"
agent       = "my_package.probelauf_adapter:make_agent"
```

If you keep API keys in a `.env` file, we recommend adding it to your `.gitignore`. Probelauf's own models run on Claude Code unless `[models]` in `probelauf.toml` says otherwise, see [Models and API keys](09-project-setup.md#models-and-api-keys).

## 5. Write scenarios

Start with real requests your agent gets. For each one, write down the start state, the message, and what must be true afterwards. Decide this from your data and policy, not from what the agent happens to do. Add a distractor for the mistake you'd expect. See [Scenario](02-scenario.md), [Checks](05-checks.md) and [Writing good scenarios](13-writing-scenarios.md).

A good first set covers:
- a few typical questions
- a few typical actions
- the unhappy paths: unknown entity, ambiguous name, already done, not allowed

## 6. Validate and draft-run

```bash
uv run probelauf validate
uv run probelauf run -c baseline -k 1
uv run probelauf show baseline@draft <scenario>
```

When the baseline fails a scenario, read the transcript. Either the agent has a real weakness, so keep the scenario, or the scenario is wrong, so fix it before release.

## Next

Release the scenarios as a benchmark and check every change against it, as in [Check a change](../quickstart.md#_3-check-a-change). Commit `.probelauf/benchmarks/`, the scenarios and the configs. [Comparing runs](08-comparing-runs.md) explains the report, the [CLI](10-cli.md#workflows) has recipes for the cases around it, such as changing a released scenario or a noisy one.
