"""JSON completions from an OpenAI-compatible Chat Completions endpoint."""

import json
import os
from typing import Any, Literal, Self

import openai
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat

from probelauf._model import Model


class LlmError(RuntimeError):
    """The model server can't be reached, rejects the request, or isn't configured."""


class ChatMessage(Model):
    """One message of a chat completion request.

    Attributes:
        role (Literal["system", "user", "assistant"]): Who wrote it.
        content (str): The message text.
    """

    role: Literal["system", "user", "assistant"]
    content: str


def as_openai_messages(messages: list[ChatMessage]) -> list[ChatCompletionMessageParam]:
    """Convert messages to the Chat Completions request format.

    Args:
        messages (list[ChatMessage]): The messages.

    Returns:
        list[ChatCompletionMessageParam]: One entry per message, in order.
    """
    out: list[ChatCompletionMessageParam] = []
    for m in messages:
        match m.role:
            case "system":
                out.append({"role": "system", "content": m.content})
            case "user":
                out.append({"role": "user", "content": m.content})
            case "assistant":
                out.append({"role": "assistant", "content": m.content})
    return out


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

    @classmethod
    def from_env(cls, prefix: str, purpose: str) -> Self:
        """Configure from ``<prefix>_BASE_URL``, ``<prefix>_API_KEY`` and ``<prefix>_MODEL``.

        Args:
            prefix (str): Environment variable prefix, e.g. ``"PROBELAUF_DRAFTER"``.
            purpose (str): Named in the error, e.g. ``"drafting"``.

        Returns:
            JsonCompleter: The configured completer.

        Raises:
            LlmError: ``<prefix>_MODEL`` isn't set.
        """
        model = os.environ.get(f"{prefix}_MODEL")
        if not model:
            raise LlmError(
                f"{purpose} needs a model: set {prefix}_MODEL (and _BASE_URL, _API_KEY), "
                "e.g. in .env"
            )
        client = OpenAI(
            base_url=os.environ.get(f"{prefix}_BASE_URL"),
            api_key=os.environ.get(f"{prefix}_API_KEY") or "unused",
        )
        return cls(model, client)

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
