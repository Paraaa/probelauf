import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import RunningServer
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion

from invoicing_example.agent import (
    DEFAULT_CONFIG,
    MAX_STEPS_REACHED,
    AgentConfig,
    AgentConfigError,
    load_config,
    run_agent,
)

CONFIG = AgentConfig(model="stub-model", system_prompt="You are a test agent.")


def _completion(content: str | None = None, *calls: tuple[str, Any]) -> ChatCompletion:
    """Build a chat completion with optional text and ``(tool name, args)`` tool calls.

    ``args`` may be a dict (sent as JSON) or a raw string (sent as is).
    """
    tool_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {"name": name, "arguments": a if isinstance(a, str) else json.dumps(a)},
        }
        for i, (name, a) in enumerate(calls)
    ]
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return ChatCompletion.model_validate(
        {
            "id": "stub",
            "object": "chat.completion",
            "created": 0,
            "model": "stub-model",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if tool_calls else "stop",
                }
            ],
        }
    )


class StubOpenAI:
    """Stands in for :class:`openai.AsyncOpenAI`; answers from a responder function.

    Attributes:
        requests (list[dict[str, Any]]): Keyword arguments of every ``create`` call, with
            ``messages`` copied at call time.
    """

    def __init__(self, respond: Callable[[int, dict[str, Any]], ChatCompletion]) -> None:
        """Create the stub.

        Args:
            respond (Callable[[int, dict[str, Any]], ChatCompletion]): Called with the
                request index and the request kwargs; returns the completion.
        """
        self.requests: list[dict[str, Any]] = []
        self.chat = self
        self.completions = self
        self._respond = respond

    async def create(self, **kwargs: Any) -> ChatCompletion:
        """Record the request and return the responder's completion."""
        kwargs["messages"] = [dict(m) for m in kwargs["messages"]]
        self.requests.append(kwargs)
        return self._respond(len(self.requests) - 1, kwargs)


def _run(stub: StubOpenAI, server: RunningServer, max_steps: int = 5, config: AgentConfig = CONFIG):
    client: AsyncOpenAI = stub  # type: ignore[assignment]
    return run_agent(config, "question", server.url, max_steps, client=client)


# --- tool loop -------------------------------------------------------------------------


def test_returns_text_reply_and_tool_results(server: RunningServer) -> None:
    script = [
        _completion(None, ("find_customers", {"name": "weber"})),
        _completion("Mark Weber is C-1."),
    ]
    stub = StubOpenAI(lambda i, _: script[i])

    reply, steps = _run(stub, server)

    assert reply == "Mark Weber is C-1."
    assert [(s.name, s.args, s.error) for s in steps] == [
        ("find_customers", {"name": "weber"}, None)
    ]
    assert steps[0].result[0]["id"] == "C-1"
    tool_message = stub.requests[1]["messages"][-1]
    assert tool_message["role"] == "tool" and tool_message["tool_call_id"] == "call_0"
    assert json.loads(tool_message["content"])[0]["name"] == "Mark Weber"


def test_stops_at_max_steps_and_asks_for_a_final_answer(server: RunningServer) -> None:
    def respond(i: int, request: dict[str, Any]) -> ChatCompletion:
        if request.get("tool_choice") == "none":
            return _completion("Final answer.")
        return _completion(None, ("get_current_date", {}))

    stub = StubOpenAI(respond)

    reply, steps = _run(stub, server, max_steps=3)

    assert reply == "Final answer."
    assert [s.name for s in steps] == ["get_current_date"] * 3
    assert len(stub.requests) == 4
    assert stub.requests[-1]["tool_choice"] == "none"


def test_max_steps_counts_parallel_calls_and_skips_the_rest(server: RunningServer) -> None:
    def respond(i: int, request: dict[str, Any]) -> ChatCompletion:
        if request.get("tool_choice") == "none":
            return _completion(None)
        return _completion("Checking.", *[("get_current_date", {})] * 3)

    stub = StubOpenAI(respond)

    reply, steps = _run(stub, server, max_steps=2)

    assert len(steps) == 2
    assert reply == "Checking."  # last text, since the final turn had none
    tool_messages = [m for m in stub.requests[-1]["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 3  # every tool call id gets an answer
    assert "budget is used up" in tool_messages[2]["content"]


def test_max_steps_reached_without_any_text(server: RunningServer) -> None:
    def respond(i: int, request: dict[str, Any]) -> ChatCompletion:
        if request.get("tool_choice") == "none":
            return _completion(None)
        return _completion(None, ("get_current_date", {}))

    reply, steps = _run(StubOpenAI(respond), server, max_steps=1)

    assert (reply, len(steps)) == (MAX_STEPS_REACHED, 1)


def test_tool_errors_are_passed_back_to_the_model(server: RunningServer) -> None:
    script = [
        _completion(None, ("get_customer", {"customer_id": "C-404"})),
        _completion(None, ("get_invoices", "{not json")),
        _completion(None, ("no_such_tool", {})),
        _completion("Sorry, I couldn't find that customer."),
    ]
    stub = StubOpenAI(lambda i, _: script[i])

    reply, steps = _run(stub, server)

    assert reply == "Sorry, I couldn't find that customer."
    assert all(s.error and s.result is None for s in steps)
    assert "C-404 not found" in steps[0].error
    assert "not valid JSON" in steps[1].error
    tool_messages = [m for m in stub.requests[-1]["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 3
    assert all(m["content"].startswith("Error: ") for m in tool_messages)
    assert "C-404 not found" in tool_messages[0]["content"]


# --- tool definitions ------------------------------------------------------------------


def test_tool_description_overrides_are_applied(server: RunningServer) -> None:
    config = AgentConfig(
        model="stub-model",
        system_prompt="Test.",
        tool_description_overrides={"find_customers": "Search customers by name."},
    )
    stub = StubOpenAI(lambda i, _: _completion("Hi."))

    _run(stub, server, config=config)

    functions = {t["function"]["name"]: t["function"] for t in stub.requests[0]["tools"]}
    assert functions["find_customers"]["description"] == "Search customers by name."
    assert functions["get_customer"]["description"] == "Get a customer by ID."
    assert functions["get_invoices"]["parameters"]["required"] == ["customer_id"]


def test_override_for_unknown_tool_fails(server: RunningServer) -> None:
    config = AgentConfig(
        model="m", system_prompt="Test.", tool_description_overrides={"cancel_invoice": "x"}
    )
    with pytest.raises(AgentConfigError, match="cancel_invoice"):
        _run(StubOpenAI(lambda i, _: _completion("Hi.")), server, config=config)


def test_sends_system_prompt_model_and_temperature(server: RunningServer) -> None:
    stub = StubOpenAI(lambda i, _: _completion("Hi."))
    _run(stub, server)
    request = stub.requests[0]
    assert (request["model"], request["temperature"]) == ("stub-model", 0.0)
    assert request["messages"][:2] == [
        {"role": "system", "content": "You are a test agent."},
        {"role": "user", "content": "question"},
    ]


# --- config ----------------------------------------------------------------------------


def test_baseline_config_takes_model_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "qwen3:8b")
    config = load_config(DEFAULT_CONFIG)
    assert config.model == "qwen3:8b"
    assert "get_current_date" in config.system_prompt


def test_config_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    with pytest.raises(AgentConfigError, match="no model"):
        AgentConfig.from_dict({"system_prompt": "x"})
    with pytest.raises(AgentConfigError, match="unknown config key.*promt"):
        AgentConfig.from_dict({"model": "m", "system_prompt": "x", "promt": "y"})
    with pytest.raises(AgentConfigError, match="temperature"):
        AgentConfig.from_dict({"model": "m", "system_prompt": "x", "temperature": "hot"})
    bad = tmp_path / "bad.yaml"
    bad.write_text("- a list\n")
    with pytest.raises(AgentConfigError, match="bad.yaml: expected a mapping"):
        load_config(bad)
