"""Optimizing prompts: train and test sets, reading and writing prompts, the loop, the CLI."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from fakes import (
    OVERDUE_RULE,
    PAY_RULE,
    ScriptedOptimizer,
    add_pay_rule,
    describe_overdue,
    forget_everything,
)
from typer.testing import CliRunner

from probelauf import (
    AgentConfig,
    AttemptFeedback,
    CompareError,
    ConfigError,
    Evaluation,
    Evaluator,
    LlmError,
    LlmOptimizer,
    OptimizationReport,
    OptimizationStarted,
    OptimizeError,
    OptimizeEvent,
    OptimizeSettings,
    Prompts,
    ProposalError,
    RoundFinished,
    RoundResult,
    RunError,
    RunReport,
    RunTable,
    Status,
    ToolSpec,
    apply_prompts,
    compare,
    dump_agent_config,
    in_split,
    load_agent_config,
    load_benchmark,
    load_project,
    load_run,
    optimize,
    read_prompts,
    release,
    resolve_run,
    run,
)
from probelauf.cli import app as cli_app
from probelauf.llm import ChatMessage
from probelauf.optimizing.optimizer import build_request, load_optimizer, pick_failures

TOML = """\
[adapters]
environment = "fakes:make_prompt_environment"
agent = "fakes:make_prompt_agent"

[run]
k = 2

[optimize]
test_share = 0.4
rounds = 2
"""

BASELINE = "system_prompt: You help the accounts team with invoices.\ntemperature: 0.0\n"

TRAIN = ["pay-001", "pay-002", "pay-004", "remind-001", "remind-002", "remind-003",
         "remind-004", "remind-006"]  # fmt: skip
TEST = ["pay-003", "pay-005", "pay-006", "remind-005"]

TOOLS = [
    ToolSpec("get_invoices", "List a customer's invoices.", read_only=True),
    ToolSpec("send_reminder", "Send a payment reminder.", read_only=False),
]


def _scenario(kind: str, n: int) -> str:
    invoice = f"INV-{n}"
    if kind == "pay":
        message = f"Mark {invoice} as paid."
        expect = f"{{table: invoices, where: {{id: {invoice}}}, equals: {{status: paid}}}}"
    else:
        message = f"Remind the customer about {invoice}."
        where = f"{{invoice_id: {invoice}}}"
        expect = f"{{table: outbox, where: {where}, equals: {where}}}"
    return f"""\
id: {kind}-{n:03d}
version: 1
clock: "2026-10-14T09:30:00Z"
user:
  opening_message: {message}
  goal: Get it done
fixtures:
  customers:
    - {{ id: C-1, name: Mark Weber }}
  invoices:
    - {{ id: {invoice}, customer_id: C-1, date: 2026-08-28, status: open }}
expected:
  end_state:
    - {expect}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project of six pay and six remind scenarios, released as ``v1``.

    The baseline config follows neither rule, so every scenario fails with it.
    """
    dot = tmp_path / ".probelauf"
    (dot / "scenarios").mkdir(parents=True)
    (dot / "configs").mkdir()
    (dot / "probelauf.toml").write_text(TOML)
    for kind in ("pay", "remind"):
        for n in range(1, 7):
            (dot / "scenarios" / f"{kind}-{n:03d}.yaml").write_text(_scenario(kind, n))
    (dot / "configs" / "baseline.yaml").write_text(BASELINE)
    release(load_project(tmp_path), "v1", "fake-1")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _optimize(project: Path, optimizer: ScriptedOptimizer, **kwargs: Any) -> OptimizationReport:
    return optimize(load_project(project), "baseline", "v1", optimizer, **kwargs)


# --- train and test set ------------------------------------------------------------------


def test_the_sets_split_the_benchmark(project: Path) -> None:
    scenarios = load_benchmark(load_project(project), "v1")

    assert [s.id for s in in_split(scenarios, "train", 0.4)] == TRAIN
    assert [s.id for s in in_split(scenarios, "test", 0.4)] == TEST


def test_a_run_on_one_set_records_it_and_never_becomes_the_latest_run(project: Path) -> None:
    p = load_project(project)
    full = run(p, "baseline", "v1", k=1)
    train = run(p, "baseline", "v1", k=1, split="train")

    loaded = load_run(p, train)
    assert loaded.info.split == "train"
    assert sorted({r.scenario_id for r in loaded.results}) == sorted(TRAIN)
    assert resolve_run(p, "baseline@v1").info.run_id == full


def test_runs_on_different_sets_are_not_compared(project: Path) -> None:
    p = load_project(project)
    train = load_run(p, run(p, "baseline", "v1", k=1, split="train"))
    test = load_run(p, run(p, "baseline", "v1", k=1, split="test"))

    with pytest.raises(CompareError, match="training set vs test set"):
        compare(train, test)


def test_an_empty_set_is_an_error_that_names_the_share(project: Path) -> None:
    p = load_project(project)
    with pytest.raises(RunError, match="test_share"):
        run(p, "baseline", "v1", k=1, split="test", scenario_filter="remind-001")


# --- prompts in the config ---------------------------------------------------------------


def test_prompts_are_the_system_prompt_and_every_tool_description() -> None:
    config = AgentConfig.from_data(
        "c", {"system_prompt": "Hi.", "tool_description_overrides": {"send_reminder": "Remind."}}
    )

    prompts = read_prompts(config, OptimizeSettings(), TOOLS)

    assert prompts == Prompts(
        system_prompt="Hi.",
        tool_descriptions={
            "get_invoices": "List a customer's invoices.",
            "send_reminder": "Remind.",
        },
    )


def test_only_descriptions_that_differ_from_the_server_become_overrides() -> None:
    config = AgentConfig.from_data(
        "c", {"system_prompt": "Hi.", "temperature": 0.0, "tool_description_overrides": {"x": "y"}}
    )
    prompts = Prompts(
        system_prompt="New.",
        tool_descriptions={"get_invoices": "List a customer's invoices.", "send_reminder": "R."},
    )

    new = apply_prompts(config, prompts, OptimizeSettings(), TOOLS, "new")

    assert new.data == {
        "system_prompt": "New.",
        "temperature": 0.0,
        "tool_description_overrides": {"send_reminder": "R."},
    }
    assert config.data["tool_description_overrides"] == {"x": "y"}


def test_without_overrides_the_key_is_left_out() -> None:
    config = AgentConfig.from_data("c", {"system_prompt": "Hi.", "tool_description_overrides": {}})
    prompts = read_prompts(config, OptimizeSettings(), TOOLS)

    new = apply_prompts(config, prompts, OptimizeSettings(), TOOLS, "new")

    assert new.data == {"system_prompt": "Hi."}


@pytest.mark.parametrize(
    ("descriptions", "settings", "message"),
    [
        ({"delete_all": "Deletes."}, OptimizeSettings(), "unknown tool"),
        ({"send_reminder": " "}, OptimizeSettings(), "empty description"),
        ({"send_reminder": "R."}, OptimizeSettings(tool_descriptions_field=None), "can't override"),
    ],
)
def test_unusable_prompts_are_refused(
    descriptions: dict[str, str], settings: OptimizeSettings, message: str
) -> None:
    config = AgentConfig.from_data("c", {"system_prompt": "Hi."})
    prompts = Prompts(system_prompt="Hi.", tool_descriptions=descriptions)

    with pytest.raises(ProposalError, match=message):
        apply_prompts(config, prompts, settings, TOOLS, "new")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "`system_prompt` must be a non-empty string"),
        ({"system_prompt": "Hi.", "tool_description_overrides": ["x"]}, "must map tool names"),
        ({"system_prompt": "Hi.", "tool_description_overrides": {"nope": "x"}}, "nope"),
    ],
)
def test_a_config_without_usable_prompts_is_an_error(data: dict[str, Any], message: str) -> None:
    with pytest.raises(OptimizeError, match=message):
        read_prompts(AgentConfig.from_data("c", data), OptimizeSettings(), TOOLS)


def test_a_written_config_loads_back_to_the_same_data(tmp_path: Path) -> None:
    data = {"system_prompt": "One.\n- two\n", "tool_description_overrides": {"a": "x\ny"}}
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "c.yaml").write_text(dump_agent_config(data))

    assert yaml.safe_load((tmp_path / "configs" / "c.yaml").read_text()) == data
    assert "system_prompt: |" in dump_agent_config(data)


# --- the loop ----------------------------------------------------------------------------


def test_candidates_that_pass_more_are_kept_and_judged_on_the_test_set(project: Path) -> None:
    events: list[OptimizeEvent] = []
    optimizer = ScriptedOptimizer([add_pay_rule, describe_overdue])

    report = _optimize(project, optimizer, on_event=events.append)

    assert [(r.round, r.accepted) for r in report.rounds] == [(1, True), (2, True)]
    assert report.rounds[0].reason == "passes more: 0% → 38%"
    assert report.rounds[1].reason == "passes more: 38% → 100%"
    assert report.best_round == 2
    assert report.baseline is not None and report.baseline.split == "train"
    assert report.test is not None
    assert report.test.baseline.metrics.success_rate == 0
    assert report.test.candidate.metrics.success_rate == 1
    assert report.test.candidate.config == "baseline-optimized"
    assert sorted(s.id for s in report.test.of_class("fixed")) == TEST
    started = [e for e in events if isinstance(e, OptimizationStarted)]
    assert [(e.train, e.test, e.rounds, e.k) for e in started] == [(8, 4, 2, 2)]
    assert [e.accepted for e in events if isinstance(e, RoundFinished)] == [True, True]


def test_the_best_config_is_written_for_review_and_nothing_else_changes(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([add_pay_rule, describe_overdue]))

    assert report.proposed_config == ".probelauf/configs/baseline-optimized.yaml"
    text = (project / report.proposed_config).read_text()
    assert text.startswith(f"# Proposed by `probelauf optimize` ({report.optimization_id})")
    config = load_agent_config(load_project(project), "baseline-optimized")
    assert PAY_RULE in config.data["system_prompt"]
    assert OVERDUE_RULE in config.data["tool_description_overrides"]["send_reminder"]
    assert config.data["temperature"] == 0.0
    assert (project / ".probelauf" / "configs" / "baseline.yaml").read_text() == BASELINE
    assert report.prompts is not None and PAY_RULE in report.prompts.system_prompt


def test_the_optimization_folder_holds_every_round_and_the_report(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([add_pay_rule, describe_overdue]))

    folder = project / ".probelauf" / "optimizations" / report.optimization_id
    assert sorted(p.name for p in folder.iterdir()) == [
        "report.json",
        "round-1.yaml",
        "round-2.yaml",
    ]
    stored = OptimizationReport.model_validate_json((folder / "report.json").read_text())
    assert stored == report
    assert report.rounds[0].config_file == (
        f".probelauf/optimizations/{report.optimization_id}/round-1.yaml"
    )


def test_the_optimizer_never_sees_the_test_set(project: Path) -> None:
    optimizer = ScriptedOptimizer([add_pay_rule, describe_overdue])

    _optimize(project, optimizer)

    seen = {f.scenario_id for best in optimizer.seen for f in best.failures}
    assert seen and seen <= set(TRAIN)
    assert all(best.split == "train" for best in optimizer.seen)


def test_the_optimizer_starts_from_the_best_and_sees_the_earlier_rounds(project: Path) -> None:
    optimizer = ScriptedOptimizer([add_pay_rule, forget_everything])

    _optimize(project, optimizer)

    assert PAY_RULE not in optimizer.seen[0].prompts.system_prompt
    assert PAY_RULE in optimizer.seen[1].prompts.system_prompt
    assert [(r.round, r.accepted) for r in optimizer.histories[1]] == [(1, True)]


def test_a_candidate_that_breaks_a_scenario_is_not_kept(project: Path) -> None:
    def pay_but_forget(prompts: Prompts) -> Prompts:
        return describe_overdue(forget_everything(prompts))

    report = _optimize(project, ScriptedOptimizer([add_pay_rule, pay_but_forget]))

    assert report.rounds[1].accepted is False
    assert report.rounds[1].reason == "breaks pay-001, pay-002, pay-004"
    assert report.best_round == 1


def test_without_an_improvement_no_config_is_written(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([forget_everything]), rounds=1)

    assert report.rounds[0].reason == "passes no more: 0% → 0%"
    assert report.best_round is None and report.test is None and report.prompts is None
    assert not (project / ".probelauf" / "configs" / "baseline-optimized.yaml").exists()


def test_an_unusable_proposal_skips_its_round(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([ProposalError("no JSON"), add_pay_rule]))

    assert report.rounds[0].accepted is False
    assert report.rounds[0].reason == "unusable: no JSON"
    assert report.rounds[0].run_id is None
    assert report.best_round == 2


def test_a_failing_optimizer_model_skips_its_round(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([LlmError("server down"), add_pay_rule]))

    assert report.rounds[0].reason == "the optimizer failed: server down"
    assert report.best_round == 2


def test_a_setup_failure_leaves_no_optimization_folder(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(toml.read_text().replace("make_prompt_environment", "not_an_agent"))

    with pytest.raises(ConfigError):
        _optimize(project, ScriptedOptimizer([add_pay_rule]))
    assert not (project / ".probelauf" / "optimizations").exists()


def test_a_proposal_without_changes_is_not_run(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([lambda p: p]), rounds=1)

    assert report.rounds[0].reason == "no change to the best prompts"
    assert report.rounds[0].run_id is None


def test_an_existing_output_config_stops_the_optimization_before_any_run(project: Path) -> None:
    (project / ".probelauf" / "configs" / "baseline-optimized.yaml").write_text(BASELINE)

    with pytest.raises(OptimizeError, match="already exists"):
        _optimize(project, ScriptedOptimizer([add_pay_rule]))
    assert not (project / ".probelauf" / "runs").exists()


def test_an_empty_test_set_stops_the_optimization(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(toml.read_text().replace("test_share = 0.4", "test_share = 0.01"))

    with pytest.raises(OptimizeError, match="no scenarios in the test set"):
        _optimize(project, ScriptedOptimizer([add_pay_rule]))


def test_ctrl_c_ends_the_optimization_with_a_report_of_the_rounds_so_far(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([add_pay_rule, KeyboardInterrupt()]))

    assert report.interrupted
    assert [r.round for r in report.rounds] == [1]
    assert report.test is None and report.proposed_config is None


def test_without_describe_only_the_system_prompt_is_optimized(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(
        toml.read_text().replace("fakes:make_prompt_environment", "fakes:make_env_without_describe")
    )
    events: list[OptimizeEvent] = []

    report = _optimize(project, ScriptedOptimizer([add_pay_rule]), rounds=1, on_event=events.append)

    assert report.rounds[0].accepted
    assert any("only the system prompt" in getattr(e, "message", "") for e in events)


# --- the evaluator, for optimizers with their own loop -----------------------------------


def test_the_evaluator_measures_prompts_on_one_set(project: Path) -> None:
    with Evaluator(load_project(project), "baseline", "v1", k=1) as evaluator:
        before = evaluator.evaluate(evaluator.prompts, "train", "baseline")
        after = evaluator.evaluate(add_pay_rule(evaluator.prompts), "train", "candidate")

    assert before.success_rate == 0 and after.success_rate == 3 / 8
    assert {f.scenario_id for f in after.failures} == {s for s in TRAIN if s.startswith("remind")}
    failure = after.failures[0]
    assert failure.message.startswith("Remind the customer about")
    assert failure.failed_checks[0].name == "end_state[0]"


# --- the built-in optimizer --------------------------------------------------------------


class _Model:
    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.calls: list[list[ChatMessage]] = []

    @property
    def model(self) -> str:
        return "fake-optimizer"

    def complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        self.calls.append(list(messages))
        return self.replies[len(self.calls) - 1]


def _evaluation(project: Path) -> Evaluation:
    with Evaluator(load_project(project), "baseline", "v1", k=1) as evaluator:
        return evaluator.evaluate(evaluator.prompts, "train", "baseline")


def test_the_llm_optimizer_keeps_descriptions_it_doesnt_change(project: Path) -> None:
    best = _evaluation(project)
    reply = {"analysis": "It never acts.", "system_prompt": "Act.", "tool_descriptions": {
        "send_reminder": "Send a reminder for an overdue invoice."}}  # fmt: skip
    optimizer = LlmOptimizer(_Model([json.dumps(reply)]))

    proposal = optimizer.propose(best, [], TOOLS)

    assert proposal.analysis == "It never acts."
    assert proposal.prompts.system_prompt == "Act."
    assert proposal.prompts.tool_descriptions["send_reminder"].endswith("overdue invoice.")
    assert proposal.prompts.tool_descriptions["get_invoices"] == "List a customer's invoices."


def test_the_llm_optimizer_retries_once_with_the_error(project: Path) -> None:
    best = _evaluation(project)
    model = _Model(["{}", json.dumps({"system_prompt": "Act."})])

    proposal = LlmOptimizer(model).propose(best, [], TOOLS)

    assert proposal.prompts.system_prompt == "Act."
    assert "system_prompt" in model.calls[1][-1].content


def test_the_llm_optimizer_gives_up_after_the_retry(project: Path) -> None:
    with pytest.raises(ProposalError, match="no valid proposal from fake-optimizer"):
        LlmOptimizer(_Model(["{}", "nope"])).propose(_evaluation(project), [], TOOLS)


def test_the_request_shows_prompts_tools_failures_and_earlier_rounds(project: Path) -> None:
    best = _evaluation(project)
    history = [RoundResult(round=1, success_rate=0.25, accepted=False, reason="breaks x",
                           analysis="Tried a rule.")]  # fmt: skip
    text = build_request(best, history, TOOLS)

    assert "You help the accounts team with invoices." in text
    assert "### send_reminder (changes data)" in text
    assert "Mark INV-1 as paid." in text and "Failed check end_state[0]" in text
    assert "Round 1: 25%, not kept (breaks x). Analysis: Tried a rule." in text
    assert "pay-001" not in text


def test_failures_show_one_attempt_per_scenario_first_and_errors_last() -> None:
    def f(sid: str, repeat: int, status: Status = "fail") -> AttemptFeedback:
        return AttemptFeedback(scenario_id=sid, repeat=repeat, status=status, message="m")

    failures = [f("a", 1), f("a", 2), f("b", 1, "error"), f("c", 1)]

    picked = pick_failures(failures, 3)

    assert [(x.scenario_id, x.repeat) for x in picked] == [("a", 1), ("c", 1), ("a", 2)]


def test_the_optimizer_factory_comes_from_probelauf_toml(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(toml.read_text() + 'optimizer = "fakes:make_scripted_optimizer"\n')

    assert isinstance(load_optimizer(load_project(project)), ScriptedOptimizer)


def test_a_factory_that_returns_no_optimizer_is_an_error(project: Path) -> None:
    toml = project / ".probelauf" / "probelauf.toml"
    toml.write_text(toml.read_text() + 'optimizer = "fakes:not_an_agent"\n')

    with pytest.raises(ConfigError, match="no Optimizer"):
        load_optimizer(load_project(project))


def test_the_built_in_optimizer_needs_its_endpoint(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROBELAUF_OPTIMIZER_MODEL", raising=False)

    with pytest.raises(ConfigError, match="PROBELAUF_OPTIMIZER_MODEL"):
        load_optimizer(load_project(project))


# --- the command -------------------------------------------------------------------------


def test_the_optimize_command_prints_the_report(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        cli_app, "_optimizer", lambda _p: ScriptedOptimizer([add_pay_rule, describe_overdue])
    )

    result = CliRunner().invoke(
        cli_app.app, ["optimize", "-c", "baseline", "-b", "v1", "-f", "json"]
    )

    assert result.exit_code == 0, result.output
    report = OptimizationReport.model_validate_json(result.stdout)
    assert report.best_round == 2
    text = CliRunner().invoke(
        cli_app.app, ["optimize", "-c", "baseline", "-b", "v1", "--out", "again", "--rounds", "1"]
    )
    assert text.exit_code == 0, text.output
    assert "proposed config" in text.stdout and "again.yaml" in text.stdout
    assert "round 1: asking the optimizer" in text.stderr


def test_run_split_runs_one_set(project: Path) -> None:
    result = CliRunner().invoke(
        cli_app.app,
        ["run", "-c", "baseline", "-b", "v1", "-k", "1", "--split", "test", "-f", "json"],
    )

    assert result.exit_code == 0, result.output
    report = RunReport.model_validate_json(result.stdout)
    assert report.summary.split == "test"
    assert sorted(s.id for s in report.scenarios) == TEST


def test_the_table_command_puts_the_optimization_runs_side_by_side(project: Path) -> None:
    report = _optimize(project, ScriptedOptimizer([add_pay_rule, describe_overdue]))
    assert report.test is not None
    run_ids = [
        report.test.baseline.run_id,
        report.test.candidate.run_id,
        *(r.run_id for r in report.rounds if r.run_id),
    ]

    result = CliRunner().invoke(cli_app.app, ["table", *run_ids, "-f", "json"])

    assert result.exit_code == 0, result.output
    table = RunTable.model_validate_json(result.stdout)
    assert [c.label for c in table.columns] == [
        "baseline",
        "baseline-optimized",
        "baseline-optimized-r1",
    ]
    assert table.columns[1].configs == ["baseline-optimized", "baseline-optimized-r2"]
    assert {r.split for r in table.scenarios} == {"train", "test"}
    text = CliRunner().invoke(cli_app.app, ["table", *run_ids])
    assert "training set" in text.stdout and "test set" in text.stdout
