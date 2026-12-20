"""JSON completions from an OpenAI-compatible endpoint or from the user's Claude Code."""

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal, cast

import openai
from openai import OpenAI
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionMessageParam,
    ChatCompletionSystemMessageParam,
    ChatCompletionUserMessageParam,
)
from openai.types.chat.completion_create_params import ResponseFormat

from probelauf._model import Model
from probelauf.constants import CLAUDE_CODE_COMMAND, CLAUDE_CODE_FLAGS, CLAUDE_CODE_TIMEOUT
from probelauf.exceptions import LlmError
from probelauf.project.settings import ModelSettings


class ChatMessage(Model):
    """One message of a chat completion request.

    Attributes:
        role (Literal["system", "user", "assistant"]): Who wrote it.
        content (str): The message text.
    """

    role: Literal["system", "user", "assistant"]
    content: str


_PARAMS = {
    "system": ChatCompletionSystemMessageParam,
    "user": ChatCompletionUserMessageParam,
    "assistant": ChatCompletionAssistantMessageParam,
}


def as_openai_messages(messages: list[ChatMessage]) -> list[ChatCompletionMessageParam]:
    """Convert messages to the Chat Completions request format.

    Args:
        messages (list[ChatMessage]): The messages.

    Returns:
        list[ChatCompletionMessageParam]: One entry per message, in order.
    """
    return [_PARAMS[m.role](role=m.role, content=m.content) for m in messages]


class JsonCompleter:
    """Ask a model for JSON matching a schema.

    Uses ``response_format={"type": "json_schema"}`` (not strict, so schemas may contain free
    objects). If the server rejects that, it falls back to ``{"type": "json_object"}`` with
    the schema in the last user message, and stays on the fallback.

    Attributes:
        client (OpenAI): The API client.
    """

    def __init__(
        self,
        model: str,
        client: OpenAI,
        temperature: float = 0.0,
        *,
        strict: bool = False,
        schema_name: str = "reply",
    ) -> None:
        """Create a completer.

        Args:
            model (str): Model name.
            client (OpenAI): Configured API client.
            temperature (float): Sampling temperature.
            strict (bool): Ask for strict schema adherence. Only for schemas without free
                objects.
            schema_name (str): Name of the schema in the request.
        """
        self._model = model
        self.client = client
        self.temperature = temperature
        self.strict = strict
        self.schema_name = schema_name
        self._json_schema_supported = True

    @property
    def model(self) -> str:
        """str: Model name."""
        return self._model

    def complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        """Return the model's reply to ``messages``, constrained to ``schema`` if supported.

        Args:
            messages (list[ChatMessage]): Chat messages, ending with a user message.
            schema (dict[str, Any]): JSON schema of the expected reply.

        Returns:
            str: The reply text, normally a JSON object. Not validated here.

        Raises:
            LlmError: The request failed.
        """
        try:
            if self._json_schema_supported:
                try:
                    return self._create(
                        messages,
                        {
                            "type": "json_schema",
                            "json_schema": {
                                "name": self.schema_name,
                                "schema": schema,
                                "strict": self.strict,
                            },
                        },
                    )
                except (openai.BadRequestError, openai.UnprocessableEntityError):
                    self._json_schema_supported = False
            last = messages[-1]
            hint = f"\n\nRespond with JSON matching this schema:\n{json.dumps(schema)}"
            with_schema = [
                *messages[:-1],
                last.model_copy(update={"content": last.content + hint}),
            ]
            return self._create(with_schema, {"type": "json_object"})
        except openai.APIError as e:
            raise LlmError(f"request to {self._model} failed: {type(e).__name__}: {e}") from e

    def _create(self, messages: list[ChatMessage], response_format: ResponseFormat) -> str:
        response = self.client.chat.completions.create(
            model=self._model,
            messages=as_openai_messages(messages),
            temperature=self.temperature,
            response_format=response_format,
        )
        return response.choices[0].message.content or ""


class ClaudeCodeCompleter:
    """Ask the user's installed Claude Code for JSON matching a schema.

    Runs ``claude -p`` headless with ``--json-schema``, without tools, MCP servers or skills,
    in an empty temporary directory, so the model sees only the messages. Claude Code uses
    the login of the person running Probelauf; Probelauf never reads or passes credentials.
    """

    def __init__(
        self,
        model: str,
        *,
        command: str | None = None,
        timeout: float = CLAUDE_CODE_TIMEOUT,
    ) -> None:
        """Create a completer.

        Args:
            model (str): Model alias or name for ``--model``, e.g. ``"sonnet"``.
            command (str | None): The Claude Code executable, default
                :data:`~probelauf.constants.CLAUDE_CODE_COMMAND`.
            timeout (float): Seconds one call may take.
        """
        self._model = model
        self.command = command or CLAUDE_CODE_COMMAND
        self.timeout = timeout

    @property
    def model(self) -> str:
        """str: ``claude-code/`` and the model, recorded wherever a model name is."""
        return f"claude-code/{self._model}"

    def complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        """Return Claude's reply to ``messages`` as a JSON object matching ``schema``.

        System messages become ``--system-prompt``; the rest is sent on standard input, as a
        transcript if there is more than one message.

        Args:
            messages (list[ChatMessage]): Chat messages, ending with a user message.
            schema (dict[str, Any]): JSON schema of the expected reply.

        Returns:
            str: The reply, a JSON object. Not validated against ``schema`` here.

        Raises:
            LlmError: ``claude`` is missing, times out, or reports an error, e.g. because
                nobody is logged in or the plan's limit is reached.
        """
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        args = [
            self.command,
            *CLAUDE_CODE_FLAGS,
            "--model",
            self._model,
            "--json-schema",
            json.dumps(schema),
        ]
        if system:
            args += ["--system-prompt", system]
        with tempfile.TemporaryDirectory(prefix="probelauf-claude-") as cwd:
            try:
                done = subprocess.run(
                    args,
                    input=_transcript([m for m in messages if m.role != "system"]),
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    timeout=self.timeout,
                    check=False,
                )
            except FileNotFoundError:
                raise LlmError(
                    f"{self.command!r} not found: install Claude Code, or choose another backend"
                ) from None
            except subprocess.TimeoutExpired:
                raise LlmError(f"{self.model} took longer than {self.timeout:g} s") from None
        return self._parse(done)

    def _parse(self, done: subprocess.CompletedProcess[str]) -> str:
        try:
            result = cast(dict[str, Any], json.loads(done.stdout))
        except json.JSONDecodeError:
            detail = (done.stderr or done.stdout).strip() or f"exit code {done.returncode}"
            raise LlmError(f"{self.model} failed: {detail}") from None
        if done.returncode != 0 or result.get("is_error") or result.get("subtype") != "success":
            detail = result.get("result") or result.get("subtype") or f"exit {done.returncode}"
            raise LlmError(f"{self.model} failed: {detail}")
        if (structured := result.get("structured_output")) is not None:
            return json.dumps(structured)
        return str(result.get("result", ""))


def _transcript(messages: list[ChatMessage]) -> str:
    """Render the non-system messages as one prompt."""
    if len(messages) == 1:
        return messages[0].content
    return "\n\n".join(f"[{m.role}]\n{m.content}" for m in messages)


def completer_from_settings(
    settings: ModelSettings, env_file: Path | None = None, *, schema_name: str = "reply"
) -> JsonCompleter | ClaudeCodeCompleter:
    """Create the completer a role's ``backend`` asks for.

    Args:
        settings (ModelSettings): A role from ``[models]``, e.g. ``project.models.drafter``.
        env_file (Path | None): Where to look for the API key of an ``openai`` backend.
        schema_name (str): Name of the schema in requests to an OpenAI-compatible endpoint.

    Returns:
        JsonCompleter | ClaudeCodeCompleter: A :class:`ClaudeCodeCompleter` for
        ``claude-code``, otherwise a :class:`JsonCompleter` on the endpoint.

    Raises:
        ConfigError: The named API key variable isn't set.
    """
    if settings.backend == "claude-code":
        return ClaudeCodeCompleter(settings.model_name)
    return JsonCompleter(settings.model_name, settings.client(env_file), schema_name=schema_name)
