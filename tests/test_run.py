import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeAgent, FakeEnvironment, FakeExtractor

from probelauf import (
    AgentTurn,
    AttemptFinished,
    Check,
    HistoryMessage,
    Notice,
    Origin,
    Price,
    ReferenceCall,
    Result,
    RunEvent,
    RunInterrupted,
    RunStarted,
    Scenario,
    Snapshot,
    ToolCall,
    Usage,
    load_run,
    load_scenario,
    load_transcript,
)
from probelauf.project.config import AgentConfig, Project, load_project
from probelauf.running.exceptions import RunError, SetupError
from probelauf.running.run import run, run_attempt, run_scenarios, running_environment

EXAMPLE = Path(__file__).parent / "data" / "scenarios" / "example-001.yaml"
TOML = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
CONFIG = AgentConfig(name="baseline", data={}, sha256="abc")
SCENARIO = load_scenario(EXAMPLE)
OTHER = SCENARIO.model_copy(update={"id": "other-scenario"})
MESSAGE = SCENARIO.user.opening_message


@pytest.fixture
def project(tmp_path: Path) -> Project:
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML + "\n[run]\nk = 2\n")
    (dot / "configs" / "baseline.yaml").write_text("default_reply: hello\n")
    (dot / "scenarios" / "a.yaml").write_text(EXAMPLE.read_text())
    (dot / "scenarios" / "b.yaml").write_text(
        EXAMPLE.read_text().replace("invoice-payment-check-001", "other-scenario")
    )
    return load_project(tmp_path)


def _run(
    project: Project,
    env: FakeEnvironment,
    agent: FakeAgent,
    scenarios: list[Scenario] | None = None,
    k: int = 1,
    **kwargs: Any,
) -> tuple[str, list[RunEvent]]:
    events: list[RunEvent] = []
    kwargs.setdefault("extractor", FakeExtractor())
    run_id = run_scenarios(
        env,
        agent,
        CONFIG,
        scenarios or [SCENARIO],
        runs_dir=project.runs_dir,
        benchmark="draft",
        k=k,
        max_steps_default=project.max_steps_default,
        on_event=events.append,
        **kwargs,
    )
    return run_id, events


def test_k_repeats_produce_k_results_per_scenario(project: Project) -> None:
    env = FakeEnvironment()
    run_id, events = _run(project, env, FakeAgent(env=env), [SCENARIO, OTHER], k=3)

    results = load_run(project, run_id).results
    assert Counter(r.scenario_id for r in results) == {SCENARIO.id: 3, OTHER.id: 3}
    assert [r.repeat for r in results] == [1, 2, 3, 1, 2, 3]
    assert {r.status for r in results} == {"pass"}
    assert env.calls == [
        "setup",
        *[f"reset:{SCENARIO.id}"] * 3,
        *[f"reset:{OTHER.id}"] * 3,
        "teardown",
    ]
    assert isinstance(events[0], RunStarted) and events[0].attempts == 6
    finished = [e.result for e in events if isinstance(e, AttemptFinished)]
    assert [(r.scenario_id, r.repeat) for r in finished[:2]] == [(SCENARIO.id, 1), (SCENARIO.id, 2)]


def test_reset_exception_yields_an_error_and_the_run_continues(project: Project) -> None:
    class FlakyEnv(FakeEnvironment):
        def reset(self, scenario: Scenario) -> None:
            self.fail_reset = scenario.id == SCENARIO.id
            super().reset(scenario)

    env = FlakyEnv()
    run_id, events = _run(project, env, FakeAgent(env=env), [SCENARIO, OTHER])

    first, second = load_run(project, run_id).results
    assert (first.status, first.error_type, first.error) == (
        "error",
        "ResetError",
        "RuntimeError: fake reset failure",
    )
    assert second.status == "pass" and second.error_type is None
    event = events[1]
    assert isinstance(event, AttemptFinished) and event.result.error_type == "ResetError"


def test_send_exception_yields_an_error(project: Project) -> None:
    def crash(env: FakeEnvironment) -> AgentTurn:
        raise ConnectionError("model server down")

    env = FakeEnvironment()
    run_id, _ = _run(project, env, FakeAgent({MESSAGE: crash}, env=env))

    (result,) = load_run(project, run_id).results
    assert result.status == "error"
    assert result.error_type == "AgentError"
    assert result.error_label == "AgentError: ConnectionError: model server down"
    transcript = load_transcript(project, run_id, SCENARIO.id, 1)
    assert transcript.snapshot_before == SCENARIO.fixtures
    assert transcript.reply is None and transcript.snapshot_after is None


def test_snapshot_and_grading_errors(project: Project) -> None:
    class BrokenSnapshotEnv(FakeEnvironment):
        def snapshot(self) -> Snapshot:
            raise OSError("db locked")

    def bad_grader(*args: Any) -> list[Check]:
        raise KeyError("answer_facts")

    env = BrokenSnapshotEnv()
    run_id, _ = _run(project, env, FakeAgent(env=env))
    result = load_run(project, run_id).results[0]
    assert (result.status, result.error_type, result.error) == (
        "error",
        "SnapshotError",
        "before the turn: OSError: db locked",
    )

    env = FakeEnvironment()
    run_id, _ = _run(project, env, FakeAgent(env=env), grade=bad_grader)
    result = load_run(project, run_id).results[0]
    assert (result.status, result.error_type, result.error) == (
        "error",
        "GradingError",
        "KeyError: 'answer_facts'",
    )


def test_transcript_contains_both_snapshots(project: Project) -> None:
    def pay(env: FakeEnvironment) -> AgentTurn:
        env.tables["invoices"][1]["status"] = "paid"
        return AgentTurn(
            "Marked as paid.", [ToolCall(name="mark_invoice_paid", args={"invoice_id": "INV-1043"})]
        )

    env = FakeEnvironment()
    run_id, _ = _run(project, env, FakeAgent({MESSAGE: pay}, env=env))

    transcript = load_transcript(project, run_id, SCENARIO.id, 1)
    assert transcript.opening_message == MESSAGE
    assert transcript.reply == "Marked as paid."
    assert transcript.tool_calls[0].name == "mark_invoice_paid"
    assert transcript.snapshot_before is not None and transcript.snapshot_after is not None
    assert transcript.snapshot_before["invoices"][1]["status"] == "open"
    assert transcript.snapshot_after["invoices"][1]["status"] == "paid"


def test_grader_checks_decide_pass_or_fail(project: Project) -> None:
    def grader(
        scenario: Scenario, turn: AgentTurn, before: Snapshot, after: Snapshot
    ) -> list[Check]:
        return [
            Check(name="max_steps", passed=True),
            Check(name="state_unchanged", passed=before == after, detail="diff"),
        ]

    def pay(env: FakeEnvironment) -> AgentTurn:
        env.tables["invoices"][1]["status"] = "paid"
        return AgentTurn("Done.")

    env = FakeEnvironment()
    run_id, events = _run(project, env, FakeAgent({MESSAGE: pay}, env=env), grade=grader)

    (result,) = load_run(project, run_id).results
    assert result.status == "fail"
    assert [c.passed for c in result.checks] == [True, False]
    event = events[1]
    assert isinstance(event, AttemptFinished)
    assert [c.name for c in event.result.checks if not c.passed] == ["state_unchanged"]


def test_max_steps_from_scenario_or_project_default(project: Project) -> None:
    no_budget = SCENARIO.model_copy(
        update={
            "id": "no-budget",
            "expected": SCENARIO.expected.model_copy(update={"max_steps": None}),
        }
    )
    env = FakeEnvironment()
    agent = FakeAgent(env=env)
    _run(project, env, agent, [SCENARIO, no_budget])
    assert [steps for _, steps in agent.received] == [6, project.max_steps_default]


def test_teardown_is_called_on_failure(project: Project) -> None:
    class BrokenSetupEnv(FakeEnvironment):
        def setup(self) -> None:
            super().setup()
            raise OSError("port in use")

    env = BrokenSetupEnv()
    with pytest.raises(SetupError, match="environment setup failed: OSError: port in use"):
        _run(project, env, FakeAgent(env=env))
    assert env.calls == ["setup", "teardown"]


def test_ctrl_c_stops_cleanly_and_keeps_results(project: Project) -> None:
    calls = 0

    def interrupt_second(env: FakeEnvironment) -> AgentTurn:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        return AgentTurn("ok")

    env = FakeEnvironment()
    run_id, events = _run(project, env, FakeAgent({MESSAGE: interrupt_second}, env=env), k=3)

    run_ = load_run(project, run_id)
    assert run_.info.interrupted
    assert len(run_.results) == 1
    assert env.calls[-1] == "teardown"
    assert events[-1] == RunInterrupted(run_id)


# --- run() ------------------------------------------------------------------------------


def test_run_draft_uses_project_settings_and_filter(project: Project) -> None:
    extractor = FakeExtractor()
    run_id = run(project, "baseline", scenario_filter="other-*", extractor=extractor)

    run_ = load_run(project, run_id)
    assert (run_.info.benchmark, run_.info.k, run_.info.config.name) == ("draft", 2, "baseline")
    assert run_.info.environment_version == "fake-1"
    assert run_.info.extractor_model == "fake-extractor"
    assert len(extractor.calls) == 2
    transcript = load_transcript(project, run_id, "other-scenario", 1)
    assert transcript.extracted_facts == {"unpaid": ["INV-1043"], "all_paid": False}
    assert [(r.scenario_id, r.repeat) for r in run_.results] == [
        ("other-scenario", 1),
        ("other-scenario", 2),
    ]


def test_run_released_benchmark(project: Project) -> None:
    from probelauf import release

    release(project, "v1", env_version="fake-1")
    run_id = run(project, "baseline", benchmark="v1", k=1, extractor=FakeExtractor())
    run_ = load_run(project, run_id)
    assert run_.info.benchmark == "v1"
    assert len(run_.results) == 2


def test_run_warns_about_a_scenario_that_inaction_passes(project: Project) -> None:
    path = project.scenarios_dir / "a.yaml"
    path.write_text(
        path.read_text().replace(
            "  answer_facts:\n    unpaid: [INV-1043]\n    all_paid: false\n", ""
        )
    )
    events: list[RunEvent] = []
    run(project, "baseline", k=1, extractor=FakeExtractor(), on_event=events.append)
    notices = [e.message for e in events if isinstance(e, Notice)]
    assert notices == [
        "invoice-payment-check-001: an agent that does nothing passes; add "
        "answer_facts (e.g. declined: true), or an end_state the agent has to bring about"
    ]


def test_run_without_matching_scenarios(project: Project) -> None:
    with pytest.raises(RunError, match="no scenarios match 'nope-\\*'"):
        run(project, "baseline", scenario_filter="nope-*")


def test_history_reaches_the_agent_and_the_transcript(project: Project) -> None:
    history = [
        HistoryMessage(role="user", content="Did Mark pay?"),
        HistoryMessage(role="assistant", content="Which Mark?"),
    ]
    scenario = SCENARIO.model_copy(
        update={"user": SCENARIO.user.model_copy(update={"history": history})}
    )
    env = FakeEnvironment()
    agent = FakeAgent(env=env)

    run_id, _ = _run(project, env, agent, scenarios=[scenario, OTHER])

    assert agent.histories == [history, []]
    assert load_transcript(project, run_id, scenario.id, 1).history == history
    assert load_transcript(project, run_id, OTHER.id, 1).history == []


def test_origin_doesnt_change_grading(project: Project) -> None:
    origin = Origin(source_traces=["t-1"], reference_calls=[ReferenceCall(name="get_invoices")])
    with_origin = SCENARIO.model_copy(update={"id": "with-origin", "origin": origin})
    env = FakeEnvironment()
    agent = FakeAgent(default="INV-1043 is unpaid.")

    run_id, _ = _run(project, env, agent, scenarios=[SCENARIO, with_origin])

    plain, drafted = load_run(project, run_id).results
    assert [c.name for c in plain.checks] == [c.name for c in drafted.checks]
    assert plain.status == drafted.status


def test_running_environment_tears_down_and_reports_a_failing_teardown() -> None:
    class BrokenTeardownEnv(FakeEnvironment):
        def teardown(self) -> None:
            super().teardown()
            raise RuntimeError("port still in use")

    env = BrokenTeardownEnv()
    notices: list[Notice] = []
    with running_environment(env, notices.append):
        assert env.calls == ["setup"]
    assert env.calls == ["setup", "teardown"]
    assert notices == [Notice("environment teardown failed: RuntimeError: port still in use")]


def test_running_environment_raises_run_error_when_setup_fails() -> None:
    class BrokenSetupEnv(FakeEnvironment):
        def setup(self) -> None:
            super().setup()
            raise OSError("no database")

    env = BrokenSetupEnv()
    with (
        pytest.raises(SetupError, match="environment setup failed: OSError: no database"),
        running_environment(env),
    ):
        pytest.fail("the block must not run")
    assert env.calls == ["setup", "teardown"]


def test_run_scenarios_needs_no_project(tmp_path: Path) -> None:
    env = FakeEnvironment()
    runs_dir = tmp_path / "runs"

    run_id = run_scenarios(
        env,
        FakeAgent(env=env),
        CONFIG,
        [SCENARIO],
        runs_dir=runs_dir,
        benchmark="draft",
        k=2,
        extractor=FakeExtractor(),
    )

    assert not (tmp_path / ".probelauf").exists()
    assert (runs_dir / run_id / "run.json").is_file()
    assert len(list((runs_dir / run_id / "transcripts").iterdir())) == 2


def test_usage_is_recorded_and_priced(tmp_path: Path) -> None:
    env = FakeEnvironment()
    usage = Usage(input_tokens=2_000, output_tokens=500, model_calls=2, model="m-1")
    agent = FakeAgent({MESSAGE: AgentTurn("All paid.", usage=usage)}, env=env)
    runs_dir = tmp_path / "runs"

    run_id = run_scenarios(
        env,
        agent,
        CONFIG,
        [SCENARIO],
        runs_dir=runs_dir,
        benchmark="draft",
        k=1,
        pricing={"m-1": Price(input=1.0, output=4.0)},
        extractor=FakeExtractor(),
    )

    rows = json.loads((runs_dir / run_id / "results.json").read_text())
    (result,) = [Result.model_validate(r) for r in rows]
    assert result.steps == 0
    assert result.usage is not None and result.usage.cost == pytest.approx(0.004)
    assert result.usage.tokens == 2_500


def test_a_cost_the_adapter_reports_is_kept(tmp_path: Path) -> None:
    env = FakeEnvironment()
    usage = Usage(input_tokens=10, output_tokens=10, model="m-1", cost=0.5)
    agent = FakeAgent({MESSAGE: AgentTurn("All paid.", usage=usage)}, env=env)
    result, _ = run_attempt(
        env, agent, SCENARIO, 1, 5, lambda *_: [], pricing={"m-1": Price(input=1, output=1)}
    )
    assert result.usage is not None and result.usage.cost == 0.5
