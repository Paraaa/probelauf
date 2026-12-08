"""Helpdesk support agent: OpenAI Chat Completions with an MCP tool loop.

The support team talks to it in a chat. It reads its model endpoint from ``OPENAI_BASE_URL``,
``OPENAI_API_KEY`` and ``AGENT_MODEL`` (environment or ``.env``), and its behaviour from a
YAML config: model, system prompt, temperature and a tool call limit.
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self, cast

import yaml
from dotenv import find_dotenv, load_dotenv
from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp_types import CallToolResult, TextContent, Tool
from openai import AsyncOpenAI
from openai.types.chat import (
    ChatCompletionFunctionToolParam,
    ChatCompletionMessageFunctionToolCall,
    ChatCompletionMessageParam,
)

DEFAULT_SYSTEM_PROMPT = """\
You are the support assistant of a helpdesk team. You help team members look up tickets, \
write replies to customers and keep ticket statuses up to date.

Rules:
- Look tickets up with the tools; never guess ticket ids or contents.
- If a customer name matches more than one customer, ask which one is meant.
- A public comment is emailed to the customer. Only post one when the team member asks \
for a reply to the customer; otherwise add an internal note (public false).
- Never put internal notes, other customers' data or guesses into a public comment.
- Set a ticket to pending after replying with a question to the customer, and to solved \
only when the team member says the problem is solved. Never close a ticket.
- Answer briefly and name the ticket ids you looked at or changed."""
"""System prompt of the agent unless the config sets another."""


class AgentError(RuntimeError):
    """The agent is misconfigured or its model can't be reached."""


@dataclass(frozen=True)
class AgentConfig:
    """Everything that defines one agent variant.

    Attributes:
        model (str): Model name. Empty means ``AGENT_MODEL`` from the environment.
        system_prompt (str): System message of every conversation.
        temperature (float): Sampling temperature.
        max_tool_calls (int): Tool calls per answer; after that the model must answer.
    """

    model: str = ""
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    temperature: float = 0.0
    max_tool_calls: int = 8

    @classmethod
    def from_yaml(cls, path: str | Path) -> Self:
        """Load a config file. Missing keys keep their defaults.

        Args:
            path (str | Path): The YAML file.

        Returns:
            AgentConfig: The config.

        Raises:
            AgentError: The file can't be read or has unknown or invalid keys.
        """
        try:
            data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as e:
            raise AgentError(f"{path}: {e}") from e
        if not isinstance(data, dict):
            raise AgentError(f"{path}: expected a mapping")
        try:
            return cls(**cast(dict[str, Any], data))
        except TypeError as e:
            raise AgentError(f"{path}: {e}") from e


@dataclass(frozen=True)
class ToolUse:
    """One tool call the agent made.

    Attributes:
        tool (str): Tool name.
        arguments (dict[str, Any]): Arguments as sent; empty if the model sent invalid JSON.
        output (Any): The tool's result, ``None`` if it failed.
        failed (str | None): The error message, if the call failed.
    """

    tool: str
    arguments: dict[str, Any]
    output: Any = None
    failed: str | None = None


@dataclass
class Answer:
    """What the agent did for one message.

    Attributes:
        text (str): The reply shown to the team member.
        tool_uses (list[ToolUse]): Every tool call, in order.
        prompt_tokens (int): Prompt tokens over all model calls, if the server reports them.
        completion_tokens (int): Completion tokens over all model calls.
        model_calls (int): Chat completion requests.
    """

    text: str = ""
    tool_uses: list[ToolUse] = field(default_factory=list[ToolUse])
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model_calls: int = 0


class SupportAgent:
    """The support assistant, connected to one helpdesk MCP server."""

    def __init__(
        self, config: AgentConfig, mcp_url: str, client: AsyncOpenAI | None = None
    ) -> None:
        """Create the agent.

        Args:
            config (AgentConfig): The agent variant.
            mcp_url (str): Streamable HTTP endpoint of the helpdesk server.
            client (AsyncOpenAI | None): OpenAI client; by default one from the environment.
        """
        self.config = config
        self.mcp_url = mcp_url
        self._client = client

    def ask(self, message: str, chat: list[dict[str, str]] | None = None) -> Answer:
        """Answer one message from a team member.

        Args:
            message (str): The new message.
            chat (list[dict[str, str]] | None): The chat so far, oldest first, as
                ``{"role": "user" | "assistant", "content": ...}``. Tool calls of earlier
                answers aren't part of the chat.

        Returns:
            Answer: The reply and what the agent did.

        Raises:
            AgentError: No model is configured.
        """
        return asyncio.run(self._ask(message, chat or []))

    async def _ask(self, message: str, chat: list[dict[str, str]]) -> Answer:
        load_dotenv(find_dotenv(usecwd=True))
        model = self.config.model or os.environ.get("AGENT_MODEL", "")
        if not model:
            raise AgentError("no model: set `model` in the config or AGENT_MODEL")
        client = self._client or AsyncOpenAI()
        try:
            async with Client(self.mcp_url) as mcp:
                return await self._loop(model, message, chat, client, mcp)
        except BaseExceptionGroup as group:
            while len(group.exceptions) == 1 and isinstance(
                group.exceptions[0], BaseExceptionGroup
            ):
                group = cast(BaseExceptionGroup[BaseException], group.exceptions[0])
            raise group.exceptions[0] if len(group.exceptions) == 1 else group from None
        finally:
            if self._client is None:
                await client.close()

    async def _loop(
        self,
        model: str,
        message: str,
        chat: list[dict[str, str]],
        client: AsyncOpenAI,
        mcp: Client,
    ) -> Answer:
        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": self.config.system_prompt},
            *(cast(ChatCompletionMessageParam, {"role": m["role"], "content": m["content"]})
              for m in chat),
            {"role": "user", "content": message},
        ]  # fmt: skip
        tools = _openai_tools((await mcp.list_tools()).tools)
        answer = Answer()
        while True:
            budget_left = len(answer.tool_uses) < self.config.max_tool_calls
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools,
                tool_choice="auto" if budget_left else "none",
                temperature=self.config.temperature,
            )
            answer.model_calls += 1
            if response.usage is not None:
                answer.prompt_tokens += response.usage.prompt_tokens
                answer.completion_tokens += response.usage.completion_tokens
            reply = response.choices[0].message
            calls = [
                c
                for c in reply.tool_calls or []
                if isinstance(c, ChatCompletionMessageFunctionToolCall)
            ]
            if not calls or not budget_left:
                answer.text = reply.content or ""
                return answer
            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {
                                "name": c.function.name,
                                "arguments": c.function.arguments,
                            },
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                if len(answer.tool_uses) < self.config.max_tool_calls:
                    use = await _call(mcp, call.function.name, call.function.arguments)
                    answer.tool_uses.append(use)
                    content = f"Error: {use.failed}" if use.failed else _text(use.output)
                else:
                    content = "Error: not executed, the tool call limit is reached."
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})


def _openai_tools(tools: list[Tool]) -> list[ChatCompletionFunctionToolParam]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema,
            },
        }
        for t in tools
    ]


async def _call(mcp: Client, name: str, raw: str) -> ToolUse:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError as e:
        return ToolUse(name, {}, failed=f"arguments are not valid JSON: {e}")
    if not isinstance(args, dict):
        return ToolUse(name, {}, failed="arguments must be a JSON object")
    args = cast(dict[str, Any], args)
    try:
        result = await mcp.call_tool(name, args)
    except MCPError as e:
        return ToolUse(name, args, failed=str(e))
    if result.is_error:
        return ToolUse(name, args, failed=_result_text(result) or "tool call failed")
    return ToolUse(name, args, output=_result_value(result))


def _result_value(result: CallToolResult) -> Any:
    content = result.structured_content
    if content is None:
        return _result_text(result)
    return content["result"] if set(content) == {"result"} else content


def _result_text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def main(argv: list[str] | None = None) -> None:
    """Run ``ticketing-agent``: answer one message and print the tool calls and the reply.

    Args:
        argv (list[str] | None): Command line arguments, defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(prog="ticketing-agent", description="Ask the support agent.")
    parser.add_argument("message")
    parser.add_argument("--url", default="http://127.0.0.1:8766/mcp", help="MCP endpoint")
    parser.add_argument("--config", type=Path, help="agent config YAML")
    args = parser.parse_args(argv)
    try:
        config = AgentConfig.from_yaml(args.config) if args.config else AgentConfig()
        answer = SupportAgent(config, args.url).ask(args.message)
    except AgentError as e:
        sys.exit(f"ticketing-agent: {e}")
    for i, use in enumerate(answer.tool_uses, 1):
        print(f"[{i}] {use.tool}({json.dumps(use.arguments, ensure_ascii=False)})")
        print(f"    → {f'error: {use.failed}' if use.failed else _text(use.output)}")
    print()
    print(answer.text)


if __name__ == "__main__":
    main()
