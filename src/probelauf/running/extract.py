"""Fact extraction: grade ``answer_facts`` without letting an LLM judge correctness.

An LLM reads the agent's free-text reply and fills in one field per expected fact, using
``null`` for anything the reply doesn't state. It never sees the expected values. Code then
compares the extracted values with the expected ones (:func:`compare_facts`).
"""

import json
import math
import os
import re
from typing import Any, Protocol, Self, TypeGuard, cast, runtime_checkable

import openai
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError, create_model

from probelauf.core.scenario import Fact
from probelauf.llm import ChatMessage, as_openai_messages
from probelauf.project.store import Check

SYSTEM_PROMPT = (
    "You extract facts from an assistant's reply to a user's question. "
    "Report only what the reply states. If the reply doesn't state a field, use null. "
    "Don't judge whether the reply is correct and don't use outside knowledge. "
    "Give bare values: a text or list item is just the identifier, name or value itself, "
    "without labels, amounts, dates or descriptions around it. For example, from "
    "'Order A-17 (12 items) has shipped' an identifier is 'A-17', not 'Order A-17'. "
    "Respond with a single JSON object and nothing else."
)
"""Instruction for the extractor model."""

ABS_TOLERANCE = 0.01
"""Numbers match if they differ by at most this much, e.g. rounded amounts ..."""

REL_TOLERANCE = 1e-6
"""... or by at most this fraction of the larger value."""


class ExtractionError(RuntimeError):
    """The extractor isn't configured, can't be reached, or returned invalid output twice."""


@runtime_checkable
class FactExtractor(Protocol):
    """Anything that can extract facts from a reply. :class:`Extractor` is the real one."""

    @property
    def model(self) -> str:
        """str: Model name, recorded in ``run.json``."""
        ...

    def extract(self, question: str, reply: str, answer_facts: dict[str, Fact]) -> dict[str, Any]:
        """Extract one value per field of ``answer_facts`` from ``reply``.

        Args:
            question (str): The user's message, preceded by the earlier conversation
                (one ``role: text`` line per message) if the scenario has a history.
            reply (str): The agent's reply.
            answer_facts (dict[str, Fact]): The expected facts. Only names and types may be
                used; the values must not reach the model.

        Returns:
            dict[str, Any]: Field name to extracted value, ``None`` if not stated.

        Raises:
            ExtractionError: Extraction failed.
        """
        ...


class Extractor:
    """Fact extractor backed by an OpenAI-compatible Chat Completions endpoint.

    Uses ``response_format={"type": "json_schema"}``. If the server rejects that, it falls
    back to ``{"type": "json_object"}`` with the schema in the prompt, and stays on the
    fallback for later calls.

    Attributes:
        client (OpenAI): The API client.
    """

    def __init__(self, model: str, client: OpenAI) -> None:
        """Create an extractor.

        Args:
            model (str): Model name.
            client (OpenAI): Configured API client.
        """
        self._model = model
        self.client = client
        self._json_schema_supported = True

    @classmethod
    def from_env(cls) -> Self:
        """Configure from ``PROBELAUF_EXTRACTOR_BASE_URL``, ``_API_KEY`` and ``_MODEL``.

        Returns:
            Extractor: The configured extractor.

        Raises:
            ExtractionError: ``PROBELAUF_EXTRACTOR_MODEL`` isn't set.
        """
        model = os.environ.get("PROBELAUF_EXTRACTOR_MODEL")
        if not model:
            raise ExtractionError(
                "scenarios with answer_facts need a fact extractor: set "
                "PROBELAUF_EXTRACTOR_MODEL (and _BASE_URL, _API_KEY), e.g. in .env"
            )
        client = OpenAI(
            base_url=os.environ.get("PROBELAUF_EXTRACTOR_BASE_URL"),
            api_key=os.environ.get("PROBELAUF_EXTRACTOR_API_KEY") or "unused",
        )
        return cls(model, client)

    @property
    def model(self) -> str:
        """str: Model name, recorded in ``run.json``."""
        return self._model

    def extract(self, question: str, reply: str, answer_facts: dict[str, Fact]) -> dict[str, Any]:
        """Extract one value per field of ``answer_facts`` from ``reply``.

        Invalid output is retried once, with the validation error added to the conversation.

        Args:
            question (str): The user's message, preceded by the earlier conversation
                (one ``role: text`` line per message) if the scenario has a history.
            reply (str): The agent's reply.
            answer_facts (dict[str, Fact]): The expected facts. Only names and types reach
                the model, see :func:`build_schema` and :func:`build_prompt`.

        Returns:
            dict[str, Any]: Field name to extracted value, ``None`` if not stated.

        Raises:
            ExtractionError: The server can't be reached or rejects the request, or the
                output is invalid twice.
        """
        schema = build_schema(answer_facts)
        validator = _validator(answer_facts)
        messages = [
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(role="user", content=build_prompt(question, reply, answer_facts)),
        ]
        error = ""
        for _attempt in range(2):
            content = self._complete(messages, schema)
            try:
                data = json.loads(_strip_code_fence(content))
                return validator.model_validate(data).model_dump()
            except (json.JSONDecodeError, ValidationError) as e:
                error = str(e).splitlines()[0] if str(e) else type(e).__name__
                messages += [
                    ChatMessage(role="assistant", content=content),
                    ChatMessage(
                        role="user",
                        content=f"That output was invalid ({error}). "
                        "Reply with only the JSON object, matching the fields exactly.",
                    ),
                ]
        raise ExtractionError(f"extractor returned invalid output twice: {error}")

    def _complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        """One completion, with the json_schema → json_object fallback."""
        try:
            if self._json_schema_supported:
                try:
                    response = self.client.chat.completions.create(
                        model=self._model,
                        messages=as_openai_messages(messages),
                        temperature=0,
                        response_format={
                            "type": "json_schema",
                            "json_schema": {"name": "facts", "schema": schema, "strict": True},
                        },
                    )
                    return response.choices[0].message.content or ""
                except (openai.BadRequestError, openai.UnprocessableEntityError):
                    self._json_schema_supported = False
            hint = f"\n\nRespond with JSON matching this schema:\n{json.dumps(schema)}"
            with_schema = [
                *messages[:1],
                messages[1].model_copy(update={"content": messages[1].content + hint}),
                *messages[2:],
            ]
            response = self.client.chat.completions.create(
                model=self._model,
                messages=as_openai_messages(with_schema),
                temperature=0,
                response_format={"type": "json_object"},
            )
            return response.choices[0].message.content or ""
        except openai.APIError as e:
            raise ExtractionError(f"extractor request failed: {type(e).__name__}: {e}") from e


def build_schema(answer_facts: dict[str, Fact]) -> dict[str, Any]:
    """Build the JSON schema for the extractor's output.

    Each fact becomes a required, nullable field typed from its expected value: ``bool`` →
    boolean, ``int``/``float`` → number, ``str`` → string, ``list[str]`` → array of strings,
    ``list[number]`` → array of numbers. An empty list counts as a list of strings.

    Args:
        answer_facts (dict[str, Fact]): The expected facts.

    Returns:
        dict[str, Any]: A JSON schema object, valid for OpenAI's strict mode.

    Raises:
        ValueError: A list mixes strings and numbers.
    """
    return {
        "type": "object",
        "properties": {name: _field_schema(value) for name, value in answer_facts.items()},
        "required": list(answer_facts),
        "additionalProperties": False,
    }


def build_prompt(question: str, reply: str, answer_facts: dict[str, Fact]) -> str:
    """Build the user message for the extractor. It never contains the expected values.

    Args:
        question (str): The user's message.
        reply (str): The agent's reply.
        answer_facts (dict[str, Fact]): Only the names and types are used.

    Returns:
        str: The prompt.
    """
    fields = "\n".join(f"- {name} ({_type_hint(value)})" for name, value in answer_facts.items())
    return (
        f"Question:\n{question}\n\n"
        f"Reply:\n{reply}\n\n"
        f"Extract these fields from the reply (null if the reply doesn't state it):\n{fields}"
    )


def compare_facts(expected: dict[str, Fact], extracted: dict[str, Any]) -> Check:
    """Compare extracted facts with the expected ones.

    ``null`` fails. Lists compare as sets. Strings are stripped and case-folded. Numbers
    match within :data:`REL_TOLERANCE` or :data:`ABS_TOLERANCE`. Bools compare exactly.

    Args:
        expected (dict[str, Fact]): From :attr:`~probelauf.core.scenario.Expected.answer_facts`.
        extracted (dict[str, Any]): From :meth:`FactExtractor.extract`.

    Returns:
        Check: ``answer_facts``. The detail lists every mismatching field, e.g.
        ``unpaid: expected {INV-1043}, got {INV-1022, INV-1043}``. ``data`` holds the
        extracted values.
    """
    mismatches = [
        f"{name}: expected {_render(value)}, got {_render(extracted.get(name))}"
        for name, value in expected.items()
        if not _fact_matches(value, extracted.get(name))
    ]
    return Check(
        name="answer_facts",
        passed=not mismatches,
        detail="; ".join(mismatches) or None,
        data={"extracted": extracted},
    )


# --- helpers ---------------------------------------------------------------------------


def _kind(value: Fact) -> str:
    """One of ``boolean``, ``number``, ``string``, ``strings``, ``numbers``."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    if all(isinstance(v, str) for v in value):
        return "strings"
    if all(isinstance(v, int | float) and not isinstance(v, bool) for v in value):
        return "numbers"
    raise ValueError(f"list facts must hold only strings or only numbers, got {value!r}")


def _field_schema(value: Fact) -> dict[str, Any]:
    kind = _kind(value)
    if kind in ("strings", "numbers"):
        item = "string" if kind == "strings" else "number"
        return {"type": ["array", "null"], "items": {"type": item}}
    return {"type": [kind, "null"]}


def _type_hint(value: Fact) -> str:
    return {
        "boolean": "true or false",
        "number": "number",
        "string": "text",
        "strings": "list of text values",
        "numbers": "list of numbers",
    }[_kind(value)]


def _validator(answer_facts: dict[str, Fact]) -> type[BaseModel]:
    """A pydantic model with one nullable, required field per fact."""
    python_types: dict[str, Any] = {
        "boolean": bool,
        "number": float,
        "string": str,
        "strings": list[str],
        "numbers": list[float],
    }
    fields: dict[str, Any] = {
        name: (python_types[_kind(value)] | None, ...) for name, value in answer_facts.items()
    }
    return create_model("ExtractedFacts", __config__=ConfigDict(extra="ignore"), **fields)


def _fact_matches(expected: Fact, got: JsonValue) -> bool:
    if got is None:
        return False
    if isinstance(expected, bool):
        return isinstance(got, bool) and got == expected
    if isinstance(expected, int | float):
        return _is_number(got) and _close(expected, got)
    if isinstance(expected, str):
        return isinstance(got, str) and _norm(got) == _norm(expected)
    if not isinstance(got, list):
        return False
    if _kind(expected) == "strings":
        texts = [g for g in got if isinstance(g, str)]
        return len(texts) == len(got) and {_norm(g) for g in texts} == {
            _norm(e) for e in expected if isinstance(e, str)
        }
    numbers = [g for g in got if _is_number(g)]
    if len(numbers) != len(got):
        return False
    want = [e for e in expected if _is_number(e)]
    return all(any(_close(e, g) for g in numbers) for e in want) and all(
        any(_close(e, g) for e in want) for g in numbers
    )


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REL_TOLERANCE, abs_tol=ABS_TOLERANCE)


def _norm(text: str) -> str:
    return text.strip().casefold()


def _render(value: Fact | JsonValue) -> str:
    """``{a, b}`` for lists (sorted, as sets), JSON otherwise."""
    if isinstance(value, list):
        return "{" + ", ".join(sorted(str(v) for v in value)) + "}"
    return json.dumps(value, ensure_ascii=False)


_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _strip_code_fence(content: str) -> str:
    """Local models sometimes wrap JSON in a Markdown code fence."""
    match = _FENCE.match(content)
    return cast(str, match.group(1)) if match else content
