import json
from pathlib import Path
from typing import Any, cast

import pytest
from invoicing_helpers import RunningServer, StubOpenAI, completion
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion

from invoicing_example.agent import (
    DEFAULT_CONFIG,
    MAX_STEPS_REACHED,
    AgentConfig,
    AgentConfigError,
    AgentSettings,
    Step,
    load_config,
    run_agent,
)

CONFIG = AgentConfig(model="stub-model", system_prompt="You are a test agent.")


def _run(
    stub: StubOpenAI, server: RunningServer, max_steps: int = 5, config: AgentConfig = CONFIG
) -> tuple[str, list[Step]]:
    client = cast(AsyncOpenAI, stub)
    return run_agent(config, "question", server.url, max_steps, client=client)


# --- tool loop -------------------------------------------------------------------------


def test_returns_text_reply_and_tool_results(server: RunningServer) -> None:
    script = [
        completion(None, ("find_customers", {"name": "weber"})),
        completion("Mark Weber is C-1."),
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


def test_history_goes_between_system_prompt_and_message(server: RunningServer) -> None:
    stub = StubOpenAI(lambda i, _: completion("Mark Weber has one open invoice."))
    client = cast(AsyncOpenAI, stub)
    history = [
        {"role": "user", "content": "Did Mark pay?"},
        {"role": "assistant", "content": "Which Mark?"},
    ]

    run_agent(CONFIG, "Weber", server.url, 5, history=history, client=client)

    assert stub.requests[0]["messages"] == [
        {"role": "system", "content": CONFIG.system_prompt},
        *history,
        {"role": "user", "content": "Weber"},
    ]


def test_history_tool_calls_become_calls_and_tool_results(server: RunningServer) -> None:
    stub = StubOpenAI(lambda i, _: completion("Reminder sent."))
    client = cast(AsyncOpenAI, stub)
    found = [{"id": "C-1", "name": "Mark Weber"}]
    history = [
        {"role": "user", "content": "Remind Mark."},
        {
            "role": "assistant",
            "content": "Which Mark?",
            "tool_calls": [
                {"name": "find_customers", "args": {"name": "Mark"}, "result": found},
                {"name": "get_customer", "args": {"customer_id": "C-9"}, "error": "not found"},
            ],
        },
    ]

    run_agent(CONFIG, "Weber", server.url, 5, history=history, client=client)

    messages = stub.requests[0]["messages"]
    assert messages[1] == {"role": "user", "content": "Remind Mark."}
    calls = messages[2]["tool_calls"]
    assert messages[2]["role"] == "assistant" and messages[2]["content"] is None
    assert [(c["id"], c["function"]["name"]) for c in calls] == [
        ("history_1_0", "find_customers"),
        ("history_1_1", "get_customer"),
    ]
    assert json.loads(calls[0]["function"]["arguments"]) == {"name": "Mark"}
    assert messages[3] == {
        "role": "tool",
        "tool_call_id": "history_1_0",
        "content": json.dumps(found, ensure_ascii=False),
    }
    assert messages[4] == {
        "role": "tool",
        "tool_call_id": "history_1_1",
        "content": "Error: not found",
    }
    assert messages[5] == {"role": "assistant", "content": "Which Mark?"}
    assert messages[6] == {"role": "user", "content": "Weber"}


def test_stops_at_max_steps_and_asks_for_a_final_answer(server: RunningServer) -> None:
    def respond(i: int, request: dict[str, Any]) -> ChatCompletion:
        if request.get("tool_choice") == "none":
            return completion("Final answer.")
        return completion(None, ("get_current_date", {}))

    stub = StubOpenAI(respond)

    reply, steps = _run(stub, server, max_steps=3)

    assert reply == "Final answer."
    assert [s.name for s in steps] == ["get_current_date"] * 3
    assert len(stub.requests) == 4
    assert stub.requests[-1]["tool_choice"] == "none"


def test_max_steps_counts_parallel_calls_and_skips_the_rest(server: RunningServer) -> None:
    def respond(i: int, request: dict[str, Any]) -> ChatCompletion:
        if request.get("tool_choice") == "none":
            return completion(None)
        call: tuple[str, Any] = ("get_current_date", {})
        return completion("Checking.", *[call] * 3)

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
            return completion(None)
        return completion(None, ("get_current_date", {}))

    reply, steps = _run(StubOpenAI(respond), server, max_steps=1)

    assert (reply, len(steps)) == (MAX_STEPS_REACHED, 1)


def test_tool_errors_are_passed_back_to_the_model(server: RunningServer) -> None:
    script = [
        completion(None, ("get_customer", {"customer_id": "C-404"})),
        completion(None, ("get_invoices", "{not json")),
        completion(None, ("no_such_tool", {})),
        completion("Sorry, I couldn't find that customer."),
    ]
    stub = StubOpenAI(lambda i, _: script[i])

    reply, steps = _run(stub, server)

    assert reply == "Sorry, I couldn't find that customer."
    assert all(s.error and s.result is None for s in steps)
    assert "C-404 not found" in (steps[0].error or "")
    assert "not valid JSON" in (steps[1].error or "")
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
    stub = StubOpenAI(lambda i, _: completion("Hi."))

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
        _run(StubOpenAI(lambda i, _: completion("Hi.")), server, config=config)


def test_sends_system_prompt_model_and_temperature(server: RunningServer) -> None:
    stub = StubOpenAI(lambda i, _: completion("Hi."))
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


def test_settings_come_from_the_nearest_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for var in ("AGENT_MODEL", "OPENAI_BASE_URL", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / ".env").write_text(
        "AGENT_MODEL=from-file\nOPENAI_BASE_URL=http://127.0.0.1:1234/v1\nOPENAI_API_KEY=k\n"
    )
    nested = tmp_path / "project"
    nested.mkdir()
    settings = AgentSettings.load(nested)
    assert settings.agent_model == "from-file"
    assert AgentConfig.from_dict({"system_prompt": "x"}, settings).model == "from-file"
    assert str(settings.client().base_url).startswith("http://127.0.0.1:1234/v1")

    monkeypatch.setenv("AGENT_MODEL", "from-env")
    assert AgentSettings.load(nested).agent_model == "from-env"
    (tmp_path / ".env").write_text("OPENAI_BASE_URL=nope\n")
    with pytest.raises(AgentConfigError, match="OPENAI_BASE_URL"):
        AgentSettings.load(nested)


def test_config_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    with pytest.raises(AgentConfigError, match="no model"):
        AgentConfig.from_dict({"system_prompt": "x"}, AgentSettings())
    with pytest.raises(AgentConfigError, match=r"unknown config key.*promt"):
        AgentConfig.from_dict({"model": "m", "system_prompt": "x", "promt": "y"})
    with pytest.raises(AgentConfigError, match="temperature"):
        AgentConfig.from_dict({"model": "m", "system_prompt": "x", "temperature": "hot"})
    bad = tmp_path / "bad.yaml"
    bad.write_text("- a list\n")
    with pytest.raises(AgentConfigError, match=r"bad\.yaml: expected a mapping"):
        load_config(bad)
