# Agent

The **agent under test** is your agent: the thing that reads a user message, calls tools and writes a reply. Probelauf needs very little from it, and knows nothing about how it works inside: which model, framework or prompt.

## The contract

You wrap your agent in an **agent adapter** with one method (the `AgentUnderTest` protocol in [`core/adapters.py`](../../src/probelauf/core/adapters.py)):

```python
def send(
    self,
    message: str,
    mcp_servers: list[McpServer],
    max_steps: int,
    history: list[HistoryMessage],
) -> AgentTurn: ...
```

| Argument | Meaning |
|---|---|
| `message` | The scenario's `user.opening_message`: the message under test. |
| `mcp_servers` | The endpoints from `Environment.mcp_servers()`, e.g. `McpServer("shop", "http://127.0.0.1:53817/mcp")`. Connect to these, not to a hard-coded URL: ports and hosts can change between runs. |
| `max_steps` | The scenario's `expected.max_steps`, or the project default. A **hard limit** on tool calls. |
| `history` | The scenario's `user.history`: earlier messages, each with `role` (`user` or `assistant`) and `content`, oldest first. Assistant messages may have `tool_calls` (`name`, `args`, `result`, `error`): calls the agent made before that message. Empty for a single-turn scenario. |

It returns an `AgentTurn`:

```python
@dataclass
class AgentTurn:
    reply: str                    # the final text reply
    tool_calls: list[ToolCall]    # every tool call, in order
    usage: Usage | None = None    # optional: tokens and model calls of the turn

class ToolCall(Model):             # pydantic, frozen; build it with keyword arguments
    name: str                     # tool name
    args: ToolArgs = {}           # arguments the agent sent (a dict)
    result: Any = None            # JSON-serializable result
    error: str | None = None      # error message, if the call failed
```

The same `ToolCall` appears in the scenario history, in traces and in stored transcripts.

`AgentTurn.steps` is `len(tool_calls)`. Probelauf counts steps as tool calls, so the count doesn't depend on how your agent is built inside.

**Usage** is optional. Return `Usage(input_tokens=..., output_tokens=..., model_calls=..., model="...")` summed over the turn's model calls, and every attempt records it. `compare` then shows tokens per attempt next to the pass rate, so "same pass rate, but twice the tokens" becomes visible. Set `cost` if your adapter knows it. Otherwise Probelauf computes it from a price for `model` in [`[pricing]`](09-project-setup.md#probelauf-toml). The invoicing agent adds up `response.usage` of every chat completion.

Rules for `send`:

- **Start from a fresh context** every time, then put `history` before `message`, as if those messages had been exchanged. Pass the history's tool calls in your model's own format, as calls the agent made and the results it got (the invoicing agent turns them into an assistant message with `tool_calls`, one `tool` message per result, then the reply text). Nothing may carry over to the next attempt.
- **Respect `max_steps`.** Stop calling tools once the budget is used. Giving the model one last turn without tools, so it can still answer with what it found, is a good pattern.
- **Report every tool call**, including failed ones. `tools_forbidden` and `max_steps` are judged from this list.
- **Pass tool errors back to the model**, the way you would in production, so it can react.
- **Raise on infrastructure failure.** If the model server is down, raise. Probelauf records the attempt as an `error` (`AgentError`), which never counts as an agent failure.

## Agent configs

An **agent config** is one variant of your agent: a YAML file in `.probelauf/configs/`, e.g. `baseline.yaml` and `candidate.yaml`. Its content is **opaque** to Probelauf. It's parsed and handed to your factory as a dict:

```python
def make_agent(config: dict[str, Any]) -> AgentUnderTest: ...
```

What goes into a config is up to you. Typically it's anything you want to vary between runs:

```yaml
model: my-model-v2
temperature: 0.0
system_prompt: |
  You are a support assistant for an online shop. ...
tool_description_overrides:          # test a description change without touching the server
  cancel_order: Cancel an order that hasn't shipped yet.
```

Probelauf records the config's **name and sha256** with every run. The hash is computed over the parsed content as canonical JSON, so comments and key order don't change it. `compare` uses it to tell whether two runs used the same agent.

The hash covers only what's in the file. If your factory also reads settings from elsewhere, such as an environment variable or `.env`, changing them changes the agent without changing the hash, and `compare` reports the config as unchanged. So put everything that affects behaviour (model, prompt, temperature, tool descriptions) in the config file, and keep only endpoints and credentials outside it.

::: info The examples bend this rule
The bundled examples read the model from `AGENT_MODEL` in `.env` when a config sets none, so you can try them with whatever model you have without editing their configs. That's fine as long as every run uses the same model. To compare models, write `model:` into each config, and the hash tells the runs apart.
:::

## Keep the agent independent of Probelauf

The agent itself shouldn't import Probelauf. Only the adapter does. That way the agent is the same code you deploy, and Probelauf can't accidentally change its behaviour.

```
your agent (production code)  ◄──  agent adapter (small, imports probelauf)  ◄──  Probelauf
```

## Reference implementation

The invoicing agent in [`examples/invoicing/`](../../examples/invoicing/README.md) is a small agent built on the OpenAI Chat Completions API, with a hand-written MCP tool loop. Its adapter, `InvoicingAgent`, converts the agent's steps into `ToolCall`s.
