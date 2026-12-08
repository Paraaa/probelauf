from pathlib import Path
from typing import Any

import pytest
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion
from ticketing_example.agent import AgentConfig, AgentError, SupportAgent
from ticketing_helpers import Helpdesk, StubOpenAI, completion


def _agent(helpdesk: Helpdesk, respond: Any, **config: Any) -> tuple[SupportAgent, StubOpenAI]:
    stub = StubOpenAI(respond)
    client: AsyncOpenAI = stub  # ty: ignore[invalid-assignment]
    return SupportAgent(AgentConfig(model="m", **config), helpdesk.url, client), stub


def test_the_agent_calls_tools_and_reports_them(helpdesk: Helpdesk) -> None:
    def respond(i: int, _: dict[str, Any]) -> ChatCompletion:
        if i == 0:
            return completion(None, ("find_tickets", {"customer": "Nordlicht"}))
        if i == 1:
            return completion(None, ("get_ticket", {"ticket_id": "T-404"}))
        return completion("T-1 is open.")

    agent, stub = _agent(helpdesk, respond)
    answer = agent.ask("What is open for Nordlicht?", [{"role": "user", "content": "Hi"}])

    assert answer.text == "T-1 is open."
    assert [u.tool for u in answer.tool_uses] == ["find_tickets", "get_ticket"]
    assert [t["id"] for t in answer.tool_uses[0].output] == ["T-2", "T-1"]
    assert (
        answer.tool_uses[1].failed is not None and "T-404 not found" in answer.tool_uses[1].failed
    )
    assert (answer.model_calls, answer.prompt_tokens, answer.completion_tokens) == (3, 30, 15)
    first = stub.requests[0]["messages"]
    assert [m["role"] for m in first] == ["system", "user", "user"]


def test_the_tool_call_limit_forces_an_answer(helpdesk: Helpdesk) -> None:
    def respond(i: int, kwargs: dict[str, Any]) -> ChatCompletion:
        if kwargs["tool_choice"] == "none":
            return completion("Out of steps.")
        return completion(None, ("find_tickets", {}), ("find_tickets", {"status": "open"}))

    agent, stub = _agent(helpdesk, respond, max_tool_calls=3)
    answer = agent.ask("Look everywhere.")

    assert answer.text == "Out of steps."
    assert len(answer.tool_uses) == 3
    assert stub.requests[-1]["tool_choice"] == "none"


def test_config_from_yaml(tmp_path: Path) -> None:
    path = tmp_path / "agent.yaml"
    path.write_text("system_prompt: Be brief.\nmax_tool_calls: 2\n")
    assert AgentConfig.from_yaml(path) == AgentConfig(system_prompt="Be brief.", max_tool_calls=2)

    path.write_text("prompt: typo\n")
    with pytest.raises(AgentError, match="unexpected keyword argument 'prompt'"):
        AgentConfig.from_yaml(path)
