# 05 — Invoicing agent

**Goal:** A small, honest support agent for the invoicing system, the kind a team would actually build.

**Depends on:** 04

## Scope

`examples/invoicing/src/invoicing_example/agent.py`. It must **not import `probelauf`**, so the agent stays independent of the test harness.

```python
@dataclass
class AgentConfig:
    model: str
    system_prompt: str
    temperature: float = 0.0
    tool_description_overrides: dict[str, str] = {}

@dataclass
class Step:                # one tool call
    name: str
    args: dict
    result: Any
    error: str | None

def run_agent(config: AgentConfig, message: str, server_url: str, max_steps: int) -> tuple[str, list[Step]]:
    ...
```

- An MCP client (`mcp` SDK, streamable HTTP) lists the tools and converts them to OpenAI function-tool definitions, applying `tool_description_overrides`.
- It uses the OpenAI Chat Completions API (most compatible with local servers). `OPENAI_BASE_URL`, `OPENAI_API_KEY` and the model come from env/config.
- The tool loop:
  - call the model, execute tool calls via MCP, append the results, repeat
  - stop on a final text reply, or after `max_steps` tool calls. In that case, return the last text or `"[max_steps reached]"`.
- Tool errors are passed back to the model as tool results, so the agent can react. They're recorded in `Step.error`.
- Internally async, exposed as a sync function via `asyncio.run`.
- `invoicing-agent "message" [--server URL] [--config PATH]` for manual chatting against the demo server.
- `examples/invoicing/.probelauf/configs/baseline.yaml` with a reasonable system prompt and model from env.

Extend the README with:
- how to run the agent
- a tested local model, e.g. a Qwen or Llama variant with reliable tool calling via Ollama

## Out of scope

Multi-turn conversations, streaming, retries, the Responses API.

## Done when

- With the demo server running, `invoicing-agent "Which invoices of Mark Weber are unpaid?"` returns a plausible answer, and the tool calls are printed.
- A unit test with a stubbed OpenAI client checks: the tool-loop termination at `max_steps`, tool errors passed back to the model, and description overrides applied.
