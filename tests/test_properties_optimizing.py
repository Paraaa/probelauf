"""Property tests for optimizing: prompts survive a trip through the agent config."""

from typing import Any

import yaml
from hypothesis import example, given
from hypothesis import strategies as st
from strategies import names

from probelauf import (
    AgentConfig,
    OptimizeSettings,
    Prompts,
    ToolSpec,
    apply_prompts,
    dump_agent_config,
    read_prompts,
)

descriptions = st.text(min_size=1, max_size=30).filter(lambda t: t.strip() != "")
"""Tool descriptions: not blank."""


@st.composite
def tools_and_prompts(draw: st.DrawFn) -> tuple[list[ToolSpec], Prompts]:
    """Server tools, and prompts that describe the same tools, some differently."""
    server = draw(st.dictionaries(names, descriptions, max_size=4))
    tools = [ToolSpec(n, d) for n, d in server.items()]
    changed = {n: draw(st.one_of(st.just(d), descriptions)) for n, d in server.items()}
    prompt = draw(st.text(min_size=1, max_size=40).filter(lambda t: t.strip() != ""))
    return tools, Prompts(system_prompt=prompt, tool_descriptions=changed)


extra_keys = st.dictionaries(
    st.sampled_from(["temperature", "model", "max_tokens"]),
    st.one_of(st.floats(0, 2), st.text(max_size=10), st.integers(0, 4096)),
)


@given(tools_and_prompts(), extra_keys)
def test_prompts_read_back_as_written(
    case: tuple[list[ToolSpec], Prompts], extra: dict[str, Any]
) -> None:
    tools, prompts = case
    base = AgentConfig.from_data("base", {"system_prompt": "start", **extra})

    written = apply_prompts(base, prompts, OptimizeSettings(), tools, "new")

    assert read_prompts(written, OptimizeSettings(), tools) == prompts
    assert {k: v for k, v in written.data.items() if k in extra} == extra
    overrides = written.data.get("tool_description_overrides", {})
    server = {t.name: t.description for t in tools}
    assert all(server[n] != d for n, d in overrides.items())


@given(tools_and_prompts())
@example(([], Prompts(system_prompt="0\x85")))
@example(([ToolSpec("t", "a")], Prompts(system_prompt="a\n b ", tool_descriptions={"t": "x\n"})))
def test_a_written_config_survives_yaml(case: tuple[list[ToolSpec], Prompts]) -> None:
    tools, prompts = case
    base = AgentConfig.from_data("base", {"system_prompt": "start"})
    written = apply_prompts(base, prompts, OptimizeSettings(), tools, "new")

    assert yaml.safe_load(dump_agent_config(written.data)) == written.data
