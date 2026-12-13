"""Optimizing the invoicing agent's prompts: the configs it writes, and one real optimization."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from invoicing_example.agent import AgentConfig as InvoicingAgentConfig
from invoicing_example.agent import AgentSettings
from invoicing_example.probelauf_adapter import InvoicingEnvironment
from probelauf import (
    Extractor,
    ExtractorEndpoint,
    LlmOptimizer,
    OptimizerEndpoint,
    apply_prompts,
    find_env_file,
    load_agent_config,
    load_project,
    optimize,
    read_prompts,
)

EXAMPLE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def env() -> Iterator[InvoicingEnvironment]:
    e = InvoicingEnvironment()
    e.setup()
    try:
        yield e
    finally:
        e.teardown()


def test_the_agent_accepts_the_configs_the_optimizer_writes(env: InvoicingEnvironment) -> None:
    project = load_project(EXAMPLE_DIR)
    tools = env.describe().tools
    baseline = load_agent_config(project, "baseline")
    prompts = read_prompts(baseline, project.optimize, tools)
    changed = prompts.model_copy(
        update={
            "system_prompt": prompts.system_prompt + "\n- Always name the customer.",
            "tool_descriptions": prompts.tool_descriptions
            | {"send_reminder": "Send a payment reminder for one overdue invoice."},
        }
    )

    written = apply_prompts(baseline, changed, project.optimize, tools, "candidate")
    settings = AgentSettings(agent_model="test-model")
    agent_config = InvoicingAgentConfig.from_dict(written.data, settings)

    assert agent_config.tool_description_overrides == {
        "send_reminder": "Send a payment reminder for one overdue invoice."
    }
    assert read_prompts(written, project.optimize, tools) == changed


@pytest.mark.e2e
def test_e2e_optimize_the_degraded_config(tmp_path: Path) -> None:
    settings = OptimizerEndpoint.find(find_env_file(EXAMPLE_DIR))
    if settings is None:
        pytest.skip("set PROBELAUF_OPTIMIZER_MODEL to run an optimization")
    shutil.copytree(
        EXAMPLE_DIR / ".probelauf",
        tmp_path / ".probelauf",
        ignore=shutil.ignore_patterns("runs", "optimizations"),
    )
    project = load_project(tmp_path)
    extractor = Extractor.from_settings(ExtractorEndpoint.load(find_env_file(EXAMPLE_DIR)))

    report = optimize(
        project,
        "degraded",
        "v3",
        LlmOptimizer.from_settings(settings),
        rounds=2,
        k=1,
        extractor=extractor,
    )

    print(f"\noptimizer {report.optimizer}")
    print(report.model_dump_json(indent=2, exclude={"test": {"scenarios"}}))
    assert len(report.rounds) == 2
    assert report.baseline is not None and report.baseline.split == "train"
    if report.best_round is not None:
        assert report.test is not None and report.proposed_config is not None
        assert (tmp_path / report.proposed_config).is_file()
