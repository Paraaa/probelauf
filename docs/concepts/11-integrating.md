# Integrating your own system

What you need to build to test your own agent with Probelauf, step by step. For a complete, working reference of every step, see [`examples/`](../../examples/README.md).

To start, install Probelauf in your system's repository (`uv add git+https://github.com/Paraaa/probelauf`; it isn't on PyPI yet) and run `uv run probelauf init`. It creates `.probelauf/` with `probelauf.toml`, a `baseline` config, an example scenario, an example trace and `probelauf_adapters.py`: an in-memory environment with two order tools and a fixed-reply agent, with the parts to replace marked `TODO`. `probelauf validate` and `probelauf run -c baseline` work right away, and `probelauf draft` too once a drafter model is set in `.env`, so you can try every command before writing any adapter code, then replace the templates step by step below.

::: tip Let a coding agent do it
The repository ships a Claude Code skill, [`skills/probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md), that follows these steps: it reads your system's code, writes the adapters, a baseline config and first scenarios, and runs `validate` and a draft run. Reviewing the scenarios and freezing a benchmark stay with you: it runs `approve` or `reject` only after going through a draft with you and hearing your decision, and never runs `release`.

### Claude Code skills

Probelauf ships two skills for Claude Code. `probelauf init --skills` copies them into `.claude/skills/` of your project; in a project that already has `.probelauf/`, it only copies them. Run it again after upgrading Probelauf to update them: the skills are versioned with the CLI they call.

| Skill | Ask Claude Code, for example | What it does |
|---|---|---|
| [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md) | "Integrate this system with Probelauf." | the steps on this page: adapters, a baseline config, first scenarios, `validate` and a first run |
| [`probelauf-review`](../../skills/probelauf-review/SKILL.md) | "Let's review the drafts." | goes through `drafts/` with you one by one, explains what each scenario checks, points out doubtful expectations, edits on request, and approves or rejects once you've decided, see [Review](12-drafting.md#review) |
:::

## Checklist

1. **Make your system controllable.** Reset and seed the data, freeze the clock, capture side effects.
2. **Write the environment adapter:** six methods.
3. **Write the agent adapter:** one method.
4. **Create `.probelauf/`** with `probelauf.toml` and a baseline config.
5. **Write scenarios**, starting with a few, each with distractors.
6. **Validate and do draft runs** until the baseline behaves as you expect.
7. **Release a benchmark** and record a baseline run.
8. **Compare changes** against it with `compare`, before you push them.

## 1. Make your system controllable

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

`probelauf init` creates this layout; if you wrote your adapters in your own package, point `probelauf.toml` at them instead of `probelauf_adapters.py`.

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

Add `.env` and `**/.probelauf/runs/` to `.gitignore`, and set the `PROBELAUF_EXTRACTOR_*` variables if you'll use `answer_facts`. See [Project setup](09-project-setup.md).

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

## 7. Release and record a baseline

```bash
uv run probelauf release v1
uv run probelauf run -c baseline -b v1 -k 3
```

Commit `.probelauf/benchmarks/v1.json`, the scenarios and the configs.

## 8. Compare changes

```bash
uv run probelauf run -c candidate -b v1 -k 3
uv run probelauf compare baseline@v1 candidate@v1
```

See [Comparing runs](08-comparing-runs.md) and [CLI](10-cli.md).
