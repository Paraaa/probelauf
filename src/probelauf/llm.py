"""JSON completions from an OpenAI-compatible Chat Completions endpoint."""

import json
import os
from typing import Any, Self

import openai
from openai import OpenAI


class LlmError(RuntimeError):
    """The model server can't be reached, rejects the request, or isn't configured."""


class JsonCompleter:
    """Ask a model for JSON matching a schema.

    Uses ``response_format={"type": "json_schema"}`` (not strict, so schemas may contain free
    objects). If the server rejects that, it falls back to ``{"type": "json_object"}`` with
    the schema in the last user message, and stays on the fallback.

    Attributes:
        client (OpenAI): The API client.
    """

    def __init__(self, model: str, client: OpenAI, temperature: float = 0.0) -> None:
        """Create a completer.

        Args:
            model (str): Model name.
            client (OpenAI): Configured API client.
            temperature (float): Sampling temperature.
        """
        self._model = model
        self.client = client
        self.temperature = temperature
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

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
        """Return the model's reply to ``messages``, constrained to ``schema`` if supported.

        Args:
            messages (list[dict[str, str]]): Chat messages, ending with a user message.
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
                            "json_schema": {"name": "reply", "schema": schema, "strict": False},
                        },
                    )
                except (openai.BadRequestError, openai.UnprocessableEntityError):
                    self._json_schema_supported = False
            last = messages[-1]
            with_schema = [
                *messages[:-1],
                {
                    "role": last["role"],
                    "content": last["content"]
                    + f"\n\nRespond with JSON matching this schema:\n{json.dumps(schema)}",
                },
            ]
            return self._create(with_schema, {"type": "json_object"})
        except openai.APIError as e:
            raise LlmError(f"request to {self._model} failed: {type(e).__name__}: {e}") from e

    def _create(self, messages: list[dict[str, str]], response_format: dict[str, Any]) -> str:
        response = self.client.chat.completions.create(
            model=self._model,
            messages=messages,  # type: ignore[arg-type]
            temperature=self.temperature,
            response_format=response_format,  # type: ignore[arg-type]
        )
        return response.choices[0].message.content or ""
