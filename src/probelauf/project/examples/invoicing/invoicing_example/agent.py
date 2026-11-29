"""Invoicing support agent: OpenAI Chat Completions with a hand-written MCP tool loop.

This is the agent a team would build for the invoicing system. It knows nothing about
Probelauf; ``probelauf_adapter.py`` wraps it.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Self, cast

import yaml
from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp_types import CallToolResult, TextContent, Tool
from openai import AsyncOpenAI
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionFunctionToolParam,
    ChatCompletionMessageFunctionToolCall,
    ChatCompletionMessageFunctionToolCallParam,
    ChatCompletionMessageParam,
)
from pydantic import HttpUrl, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from invoicing_example.paths import example_dir

MAX_STEPS_REACHED = "[max_steps reached]"
"""Reply when the step budget is used up and the model gave no text."""

DEFAULT_CONFIG = example_dir() / ".probelauf" / "configs" / "baseline.yaml"
"""``.probelauf/configs/baseline.yaml`` of the example, used by the CLI without ``--config``."""


class AgentConfigError(ValueError):
    """An agent config or the agent's settings are invalid."""


class AgentSettings(BaseSettings):
    """Model endpoint of the agent, from the environment and the nearest ``.env`` file.

    Attributes:
        agent_model (str | None): ``AGENT_MODEL``, used when a config sets no ``model``.
        openai_base_url (HttpUrl | None): ``OPENAI_BASE_URL``, the OpenAI-compatible server.
        openai_api_key (SecretStr | None): ``OPENAI_API_KEY``.
    """

    model_config = SettingsConfigDict(extra="ignore", frozen=True, env_ignore_empty=True)

    env_file: ClassVar[str] = ".env"

    agent_model: str | None = None
    openai_base_url: HttpUrl | None = None
    openai_api_key: SecretStr | None = None

    @classmethod
    def load(cls, directory: Path | None = None) -> Self:
        """Read the settings; a variable in the environment wins over ``.env``.

        Args:
            directory (Path | None): Where to start looking for ``.env``, upwards. Defaults to
                the current directory.

        Returns:
            AgentSettings: The settings.

        Raises:
            AgentConfigError: A setting is invalid.
        """
        start = (directory or Path.cwd()).resolve()
        env_file = next(
            (d / cls.env_file for d in (start, *start.parents) if (d / cls.env_file).is_file()),
            None,
        )
        try:
            return cls(_env_file=env_file)
        except ValidationError as e:
            err = e.errors()[0]
            raise AgentConfigError(f"{str(err['loc'][0]).upper()}: {err['msg']}") from None

    def client(self) -> AsyncOpenAI:
        """Create an OpenAI client for :attr:`openai_base_url` and :attr:`openai_api_key`.

        Returns:
            AsyncOpenAI: The client.
        """
        return AsyncOpenAI(
            base_url=str(self.openai_base_url) if self.openai_base_url else None,
            api_key=self.openai_api_key.get_secret_value() if self.openai_api_key else None,
        )


@dataclass(frozen=True)
class AgentConfig:
    """Everything that defines one agent variant.

    Attributes:
        model (str): Model name, as the OpenAI-compatible server expects it.
        system_prompt (str): System message for every conversation.
        temperature (float): Sampling temperature.
        tool_description_overrides (dict[str, str]): Tool name to a replacement for the
            description the MCP server provides.
    """

    model: str
    system_prompt: str
    temperature: float = 0.0
    tool_description_overrides: dict[str, str] = field(default_factory=dict[str, str])

    @classmethod
    def from_dict(cls, data: dict[str, Any], settings: AgentSettings | None = None) -> Self:
        """Build a config from parsed YAML.

        Args:
            data (dict[str, Any]): Config keys. ``model`` falls back to ``AGENT_MODEL``.
            settings (AgentSettings | None): Where ``AGENT_MODEL`` comes from. Defaults to
                :meth:`AgentSettings.load`.

        Returns:
            AgentConfig: The validated config.

        Raises:
            AgentConfigError: A key is unknown, or a required value is missing or invalid.
        """
        known = {"model", "system_prompt", "temperature", "tool_description_overrides"}
        unknown = sorted(set(data) - known)
        if unknown:
            raise AgentConfigError(f"unknown config key(s): {', '.join(unknown)}")

        model = data.get("model") or (settings or AgentSettings.load()).agent_model
        if not model:
            raise AgentConfigError("no model: set `model` in the config or AGENT_MODEL")
        prompt = data.get("system_prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise AgentConfigError("`system_prompt` must be a non-empty string")
        temperature = data.get("temperature", 0.0)
        if not isinstance(temperature, int | float) or isinstance(temperature, bool):
            raise AgentConfigError("`temperature` must be a number")
        overrides: object = data.get("tool_description_overrides") or {}
        if not isinstance(overrides, dict) or not all(
            isinstance(k, str) and isinstance(v, str)
            for k, v in cast(dict[object, object], overrides).items()
        ):
            raise AgentConfigError("`tool_description_overrides` must map tool names to strings")

        return cls(
            model=str(model),
            system_prompt=prompt,
            temperature=float(temperature),
            tool_description_overrides=dict(cast(dict[str, str], overrides)),
        )


def load_config(path: str | Path) -> AgentConfig:
    """Load an agent config YAML file.

    Args:
        path (str | Path): The YAML file.

    Returns:
        AgentConfig: See :meth:`AgentConfig.from_dict`.

    Raises:
        AgentConfigError: The file can't be read, isn't a YAML mapping or is invalid.
    """
    path = Path(path)
    try:
        data: object = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise AgentConfigError(f"{path}: {e}") from e
    if not isinstance(data, dict):
        raise AgentConfigError(f"{path}: expected a mapping at the top level")
    try:
        return AgentConfig.from_dict(cast(dict[str, Any], data))
    except AgentConfigError as e:
        raise AgentConfigError(f"{path}: {e}") from e


@dataclass
class Step:
    """One tool call.

    Attributes:
        name (str): Tool name.
        args (dict[str, Any]): Arguments the model sent. Empty if they weren't valid JSON.
        result (Any): Structured tool result, or its text if it has none. ``None`` on error.
        error (str | None): Error message passed back to the model, if the call failed.
    """

    name: str
    args: dict[str, Any]
    result: Any = None
    error: str | None = None


@dataclass
class TokenUsage:
    """Tokens and model calls of one :func:`run_agent` call.

    Mutable, because the tool loop adds each response's usage as it goes.

    Attributes:
        input_tokens (int): Prompt tokens, summed over all model calls.
        output_tokens (int): Completion tokens, summed over all model calls.
        model_calls (int): Chat completion requests.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    model_calls: int = 0

    def add(self, response: ChatCompletion) -> None:
        """Count one response; servers that don't report usage add only the call.

        Args:
            response (ChatCompletion): A chat completion.
        """
        self.model_calls += 1
        if response.usage is not None:
            self.input_tokens += response.usage.prompt_tokens
            self.output_tokens += response.usage.completion_tokens


def run_agent(
    config: AgentConfig,
    message: str,
    server_url: str,
    max_steps: int,
    *,
    history: list[dict[str, Any]] | None = None,
    client: AsyncOpenAI | None = None,
    usage: TokenUsage | None = None,
) -> tuple[str, list[Step]]:
    """Answer one user message, using the MCP server's tools.

    Runs the tool loop until the model replies with text or has made ``max_steps`` tool
    calls. In the second case the model gets one last turn with tools disabled, so it can
    still answer with what it found.

    Args:
        config (AgentConfig): The agent variant.
        message (str): The user's message.
        server_url (str): Streamable HTTP endpoint of the MCP server.
        max_steps (int): Maximum number of tool calls.
        history (list[dict[str, Any]] | None): Earlier messages of the conversation, each
            with ``role`` (``user`` or ``assistant``) and ``content``, oldest first. An
            assistant message may have ``tool_calls``: dicts with ``name``, ``args``,
            ``result`` and ``error``, made before its text. They go between the system
            prompt and ``message``, as tool calls and tool results the model made itself.
        client (AsyncOpenAI | None): OpenAI client. Defaults to one configured from
            :class:`AgentSettings`.
        usage (TokenUsage | None): If given, the tokens and model calls are added to it.

    Returns:
        tuple[str, list[Step]]: The final reply, or :data:`MAX_STEPS_REACHED` if the model
        gave no text, and every :class:`Step` in call order.

    Raises:
        AgentConfigError: ``tool_description_overrides`` names a tool the server lacks.
    """
    counter = usage if usage is not None else TokenUsage()
    return asyncio.run(_run(config, message, server_url, max_steps, history or [], client, counter))


async def _run(
    config: AgentConfig,
    message: str,
    server_url: str,
    max_steps: int,
    history: list[dict[str, Any]],
    client: AsyncOpenAI | None,
    usage: TokenUsage,
) -> tuple[str, list[Step]]:
    """Run :func:`_loop` in an MCP session, unwrapping the task groups the SDK raises.

    A default OpenAI client is created and closed inside the event loop; one created
    outside would be cleaned up after ``asyncio.run`` closed the loop.
    """
    owned = client is None
    openai_client = AgentSettings.load().client() if client is None else client
    try:
        async with Client(server_url) as mcp:
            return await _loop(config, message, max_steps, history, openai_client, mcp, usage)
    except BaseExceptionGroup as group:
        raise _sole_exception(group) from None
    finally:
        if owned:
            await openai_client.close()


def _sole_exception(group: BaseExceptionGroup[BaseException]) -> BaseException:
    """The only exception in (nested) single-member groups, else the group itself."""
    while len(group.exceptions) == 1:
        inner = group.exceptions[0]
        if not isinstance(inner, BaseExceptionGroup):
            return inner
        group = cast(BaseExceptionGroup[BaseException], inner)
    return group


async def _loop(
    config: AgentConfig,
    message: str,
    max_steps: int,
    history: list[dict[str, Any]],
    client: AsyncOpenAI,
    mcp: Client,
    usage: TokenUsage,
) -> tuple[str, list[Step]]:
    """The tool loop described in :func:`run_agent`."""
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": config.system_prompt},
        *_history_messages(history),
        {"role": "user", "content": message},
    ]
    steps: list[Step] = []
    last_text: str | None = None
    tools = _openai_tools((await mcp.list_tools()).tools, config.tool_description_overrides)

    while len(steps) < max_steps:
        response = await client.chat.completions.create(
            model=config.model,
            messages=messages,
            tools=tools,
            temperature=config.temperature,
        )
        usage.add(response)
        reply = response.choices[0].message
        last_text = reply.content or last_text
        # Only function tools are offered, so other kinds of tool calls can't occur.
        calls = [
            c
            for c in reply.tool_calls or []
            if isinstance(c, ChatCompletionMessageFunctionToolCall)
        ]
        if not calls:
            return reply.content or "", steps

        messages.append(
            {
                "role": "assistant",
                "content": reply.content,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.function.name, "arguments": c.function.arguments},
                    }
                    for c in calls
                ],
            }
        )
        for call in calls:
            if len(steps) < max_steps:
                step = await _call_tool(mcp, call.function.name, call.function.arguments)
                steps.append(step)
                content = f"Error: {step.error}" if step.error else _to_text(step.result)
            else:
                content = "Error: not executed, the tool call budget is used up."
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})

    response = await client.chat.completions.create(
        model=config.model,
        messages=messages,
        tools=tools,
        tool_choice="none",
        temperature=config.temperature,
    )
    usage.add(response)
    final = response.choices[0].message.content
    return final or last_text or MAX_STEPS_REACHED, steps


def _openai_tools(
    tools: list[Tool], overrides: dict[str, str]
) -> list[ChatCompletionFunctionToolParam]:
    """Convert MCP tool definitions to OpenAI function tools, applying description overrides."""
    unknown = sorted(set(overrides) - {t.name for t in tools})
    if unknown:
        raise AgentConfigError(
            f"tool_description_overrides for unknown tool(s): {', '.join(unknown)}"
        )
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": overrides.get(t.name, t.description or ""),
                "parameters": t.input_schema,
            },
        }
        for t in tools
    ]


async def _call_tool(mcp: Client, name: str, raw_args: str) -> Step:
    """Execute one tool call. Every failure becomes a :class:`Step` with ``error`` set."""
    try:
        args = json.loads(raw_args or "{}")
    except json.JSONDecodeError as e:
        return Step(name=name, args={}, error=f"arguments are not valid JSON: {e}")
    if not isinstance(args, dict):
        return Step(name=name, args={}, error="arguments must be a JSON object")
    args = cast(dict[str, Any], args)

    try:
        result = await mcp.call_tool(name, args)
    except MCPError as e:
        return Step(name=name, args=args, error=str(e))
    if result.is_error:
        return Step(name=name, args=args, error=_result_text(result) or "tool call failed")
    return Step(name=name, args=args, result=_result_value(result))


def _result_value(result: CallToolResult) -> Any:
    """Structured content without the SDK's ``{"result": ...}`` wrapper, else the text."""
    content = result.structured_content
    if content is None:
        return _result_text(result)
    if set(content) == {"result"}:
        return content["result"]
    return content


def _result_text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def _history_messages(history: list[dict[str, Any]]) -> list[ChatCompletionMessageParam]:
    """Chat messages for the history: earlier tool calls become calls and tool results."""
    messages: list[ChatCompletionMessageParam] = []
    for i, m in enumerate(history):
        calls: list[dict[str, Any]] = m.get("tool_calls") or []
        if calls:
            ids = [f"history_{i}_{j}" for j in range(len(calls))]
            tool_calls: list[ChatCompletionMessageFunctionToolCallParam] = [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": c["name"],
                        "arguments": json.dumps(c.get("args") or {}, ensure_ascii=False),
                    },
                }
                for call_id, c in zip(ids, calls, strict=True)
            ]
            messages.append({"role": "assistant", "content": None, "tool_calls": tool_calls})
            for call_id, c in zip(ids, calls, strict=True):
                error = c.get("error")
                content = f"Error: {error}" if error else _to_text(c.get("result"))
                messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
        content = cast(str, m["content"])
        if m["role"] == "user":
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": "assistant", "content": content})
    return messages


def _to_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def main(argv: list[str] | None = None) -> None:
    """Run ``invoicing-agent``: answer one message and print the tool calls and the reply.

    Args:
        argv (list[str] | None): Command line arguments, defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(prog="invoicing-agent", description="Ask the invoicing agent.")
    parser.add_argument("message")
    parser.add_argument("--server", default="http://127.0.0.1:8765/mcp", help="MCP endpoint")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="agent config YAML")
    parser.add_argument("--max-steps", type=int, default=10)
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except AgentConfigError as e:
        sys.exit(f"invoicing-agent: {e}")

    reply, steps = run_agent(config, args.message, args.server, args.max_steps)
    for i, step in enumerate(steps, 1):
        print(f"[{i}] {step.name}({json.dumps(step.args, ensure_ascii=False)})")
        outcome = f"error: {step.error}" if step.error else _to_text(step.result)
        print(f"    → {outcome}")
    print()
    print(reply)


if __name__ == "__main__":
    main()
