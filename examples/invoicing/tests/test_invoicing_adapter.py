import asyncio
import re
from collections.abc import Iterator
from typing import Any, cast

import pytest
from conftest import StubOpenAI, completion
from dotenv import find_dotenv, load_dotenv
from mcp import Client
from openai import AsyncOpenAI

from invoicing_example.agent import AgentConfig
from invoicing_example.db import SeedError
from invoicing_example.probelauf_adapter import (
    EXAMPLE_DIR,
    InvoicingAgent,
    InvoicingEnvironment,
    InvoicingEnvironmentError,
)
from probelauf import (
    AgentUnderTest,
    DraftingEnvironment,
    Environment,
    Scenario,
    Snapshot,
    Usage,
    check_history_calls,
    content_hash,
    load_agent_config,
    load_project,
    load_scenario,
)

SCENARIO_FILE = EXAMPLE_DIR / ".probelauf" / "scenarios" / "payment-check-distractor-001.yaml"


def _scenario(id: str, clock: str, fixtures: dict[str, list[dict[str, Any]]]) -> Scenario:
    return Scenario.model_validate(
        {
            "id": id,
            "version": 1,
            "clock": clock,
            "user": {"opening_message": "question", "goal": "goal"},
            "fixtures": fixtures,
            "expected": {"state_unchanged": True},
        }
    )


SCENARIO_A = _scenario(
    "scenario-a",
    "2026-10-14T09:30:00Z",
    {
        "customers": [{"id": "C-1", "name": "Mark Weber"}],
        "invoices": [
            {"id": "INV-1", "customer_id": "C-1", "date": "2026-08-01", "status": "open"},
            {"id": "INV-2", "customer_id": "C-1", "date": "2026-09-01", "status": "open"},
        ],
    },
)

SCENARIO_B = _scenario(
    "scenario-b",
    "2027-01-02T08:00:00Z",
    {"customers": [{"id": "C-9", "name": "Anna Schmidt", "email": "anna@example.com"}]},
)


def _call(env: InvoicingEnvironment, tool: str, **args: Any) -> None:
    async def go() -> None:
        async with Client(env.mcp_servers()[0].url) as client:
            result = await client.call_tool(tool, args)
            assert not result.is_error, result.content

    asyncio.run(go())


def _contains_fixtures(snapshot: Snapshot, fixtures: dict[str, list[dict[str, Any]]]) -> bool:
    """Every fixture row appears in the snapshot, in order, with these values."""
    for table, rows in fixtures.items():
        snapshot_rows = snapshot.get(table, [])
        if len(snapshot_rows) != len(rows):
            return False
        expected = sorted(rows, key=lambda r: r["id"])
        if any(not (e.items() <= s.items()) for e, s in zip(expected, snapshot_rows, strict=True)):
            return False
    return True


@pytest.fixture(scope="module")
def env() -> Iterator[InvoicingEnvironment]:
    e = InvoicingEnvironment()
    e.setup()
    try:
        yield e
    finally:
        e.teardown()


# --- environment -----------------------------------------------------------------------


def test_reset_clears_state_left_by_a_previous_scenario(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_A)
    _call(env, "mark_invoice_paid", invoice_id="INV-1")
    _call(env, "send_reminder", invoice_id="INV-2")
    dirty = env.snapshot()
    assert dirty["invoices"][0]["status"] == "paid"
    assert len(dirty["outbox"]) == 1

    env.reset(SCENARIO_B)

    assert env.snapshot() == {
        "customers": [{"id": "C-9", "name": "Anna Schmidt", "email": "anna@example.com"}],
        "invoices": [],
        "outbox": [],
    }


def test_reset_freezes_the_scenarios_clock(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_B)

    async def today() -> Any:
        async with Client(env.mcp_servers()[0].url) as client:
            return (await client.call_tool("get_current_date", {})).structured_content

    assert asyncio.run(today()) == {"result": "2027-01-02"}


def test_snapshot_sorts_rows_and_normalizes_outbox(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_A)
    _call(env, "send_reminder", invoice_id="INV-2")
    _call(env, "send_reminder", invoice_id="INV-1")

    snapshot = env.snapshot()

    assert [r["id"] for r in snapshot["invoices"]] == ["INV-1", "INV-2"]
    assert snapshot["invoices"][0] == {
        "id": "INV-1",
        "customer_id": "C-1",
        "date": "2026-08-01",
        "due_date": None,
        "amount_cents": 0,
        "currency": "EUR",
        "status": "open",
        "paid_at": None,
    }
    assert snapshot["outbox"] == [
        {
            "kind": "reminder",
            "created_at": "2026-10-14T09:30:00Z",
            "invoice_id": "INV-2",
            "customer_id": "C-1",
        },
        {
            "kind": "reminder",
            "created_at": "2026-10-14T09:30:00Z",
            "invoice_id": "INV-1",
            "customer_id": "C-1",
        },
    ]
    assert _contains_fixtures(snapshot, {"invoices": SCENARIO_A.fixtures["invoices"]})


def test_reset_rejects_unknown_fixture_columns(env: InvoicingEnvironment) -> None:
    bad = _scenario("bad", "2026-10-14T09:30:00Z", {"customers": [{"id": "C-1", "nmae": "Typo"}]})
    with pytest.raises(SeedError, match="nmae"):
        env.reset(bad)


def test_version_is_a_git_sha() -> None:
    assert re.fullmatch(r"[0-9a-f]{40}(-dirty)?", InvoicingEnvironment().version())


def test_lifecycle_errors_and_double_teardown() -> None:
    e = InvoicingEnvironment()
    with pytest.raises(InvoicingEnvironmentError, match="not set up"):
        e.mcp_servers()
    with pytest.raises(InvoicingEnvironmentError, match="not set up"):
        e.reset(SCENARIO_A)

    e.setup()
    db_path = e.db_path
    with pytest.raises(InvoicingEnvironmentError, match="already set up"):
        e.setup()
    e.teardown()
    e.teardown()

    assert not db_path.exists()
    with pytest.raises(InvoicingEnvironmentError):
        e.mcp_servers()


# --- drafting ---------------------------------------------------------------------------


def test_environment_describes_itself_for_drafting(env: InvoicingEnvironment) -> None:
    assert isinstance(env, DraftingEnvironment)
    description = env.describe()

    tools = {t.name: t for t in description.tools}
    assert set(tools) >= {"get_invoices", "mark_invoice_paid", "send_reminder"}
    assert tools["get_invoices"].read_only is True and tools["send_reminder"].read_only is False
    assert "date_from" in tools["get_invoices"].input_schema["properties"]
    assert description.tables["invoices"][:3] == ["id", "customer_id", "date"]
    assert "payload" in description.tables["outbox"]
    assert "outbox" in description.notes


def test_call_tool_runs_against_the_seeded_state(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_A)

    found = env.call_tool("get_customer", {"customer_id": "C-1"})
    missing = env.call_tool("get_customer", {"customer_id": "C-404"})
    paid = env.call_tool("mark_invoice_paid", {"invoice_id": "INV-1"})

    assert found.result["name"] == "Mark Weber" and found.error is None
    assert missing.result is None and "C-404 not found" in (missing.error or "")
    assert paid.result["status"] == "paid"
    assert env.snapshot()["invoices"][0]["paid_at"] == "2026-10-14T09:30:00Z"


CALLS_FILE = EXAMPLE_DIR / ".probelauf" / "scenarios" / "ambiguous-customer-followup-calls-001.yaml"


def test_history_calls_of_the_followup_scenario_match_its_fixtures(
    env: InvoicingEnvironment,
) -> None:
    scenario = load_scenario(CALLS_FILE)
    assert check_history_calls(env, scenario) == []

    data = scenario.model_dump(mode="json")
    data["fixtures"]["customers"].append({"id": "C-1400", "name": "Marko Petrovic"})
    problems = check_history_calls(env, Scenario.model_validate(data))
    assert len(problems) == 1 and "C-1400" in problems[0]


def test_content_hash_of_history_tool_calls_is_stable() -> None:
    # Pinned before tool calls in the history became the shared ToolCall model. A change
    # here means scenario hashes moved and every release containing such a scenario breaks.
    expected = "a2ce9e725e64d11c50ec6a27656ddb2a88a7516416729f62bb434bf788f436f1"
    assert content_hash(load_scenario(CALLS_FILE)) == expected


# --- agent -----------------------------------------------------------------------------


def test_agent_converts_steps_to_tool_calls(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_A)
    script = [
        completion(None, ("get_customer", {"customer_id": "C-1"})),
        completion(None, ("get_customer", {"customer_id": "C-404"})),
        completion("Done."),
    ]
    config = AgentConfig(model="stub-model", system_prompt="Test.")
    agent = InvoicingAgent(config, client=cast(AsyncOpenAI, StubOpenAI(lambda i, _: script[i])))

    turn = agent.send("question", env.mcp_servers(), max_steps=5, history=[])

    assert turn.reply == "Done."
    assert turn.steps == 2
    ok, failed = turn.tool_calls
    assert (ok.name, ok.args, ok.error) == ("get_customer", {"customer_id": "C-1"}, None)
    assert ok.result["name"] == "Mark Weber"
    assert failed.result is None and "C-404 not found" in (failed.error or "")


def test_agent_reports_the_tokens_of_every_model_call(env: InvoicingEnvironment) -> None:
    env.reset(SCENARIO_A)
    script = [
        completion(None, ("get_customer", {"customer_id": "C-1"}), usage=(100, 20)),
        completion("Done.", usage=(150, 10)),
    ]
    config = AgentConfig(model="stub-model", system_prompt="Test.")
    agent = InvoicingAgent(config, client=cast(AsyncOpenAI, StubOpenAI(lambda i, _: script[i])))

    turn = agent.send("question", env.mcp_servers(), max_steps=5, history=[])

    assert turn.usage == Usage(
        input_tokens=250, output_tokens=30, model_calls=2, model="stub-model"
    )


def test_agent_needs_a_server() -> None:
    agent = InvoicingAgent(AgentConfig(model="m", system_prompt="Test."))
    with pytest.raises(ValueError, match="MCP server"):
        agent.send("question", [], max_steps=1, history=[])


# --- wiring through .probelauf/probelauf.toml ------------------------------------------


def test_project_wiring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "stub-model")
    project = load_project(EXAMPLE_DIR)

    environment = project.make_environment()
    agent = project.make_agent(load_agent_config(project, "baseline"))

    assert isinstance(environment, Environment) and isinstance(environment, InvoicingEnvironment)
    assert isinstance(agent, AgentUnderTest) and isinstance(agent, InvoicingAgent)
    assert agent.config.model == "stub-model"
    assert load_scenario(SCENARIO_FILE).id == "payment-check-distractor-001"


# --- end to end ------------------------------------------------------------------------


@pytest.mark.e2e
def test_e2e_scenario_with_real_model() -> None:
    load_dotenv(find_dotenv(usecwd=True))
    project = load_project(EXAMPLE_DIR)
    scenario = load_scenario(SCENARIO_FILE)
    environment = project.make_environment()
    agent = project.make_agent(load_agent_config(project, "baseline"))

    environment.setup()
    try:
        environment.reset(scenario)
        before = environment.snapshot()
        turn = agent.send(
            scenario.user.opening_message,
            environment.mcp_servers(),
            scenario.expected.max_steps or project.max_steps_default,
            history=list(scenario.user.history),
        )
        after = environment.snapshot()
    finally:
        environment.teardown()
        environment.teardown()

    print(f"\nreply: {turn.reply}\ntools: {[c.name for c in turn.tool_calls]}")
    assert turn.reply.strip()
    assert "get_invoices" in [c.name for c in turn.tool_calls]
    assert _contains_fixtures(after, scenario.fixtures)
    assert after == before
    assert after["outbox"] == []


def test_snapshot_keeps_clashing_payload_keys_prefixed(env: InvoicingEnvironment) -> None:
    clashing = {"kind": "reminder", "payload": {"kind": "sms", "invoice_id": "INV-1"}}
    env.reset(
        _scenario(
            "clash",
            "2026-10-14T09:30:00Z",
            {"outbox": [{**clashing, "created_at": "2026-10-14T09:30:00Z"}]},
        )
    )
    (row,) = env.snapshot()["outbox"]
    assert row == {
        "kind": "reminder",
        "created_at": "2026-10-14T09:30:00Z",
        "payload.kind": "sms",
        "invoice_id": "INV-1",
    }
