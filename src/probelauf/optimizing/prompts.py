"""The prompts an optimizer changes: the system prompt and the tool descriptions.

They live in the agent config, under the keys ``[optimize]`` in ``probelauf.toml`` names.
Tool descriptions are written as overrides: the agent shows the model the config's text
instead of the server's, so the system under test stays untouched. Better descriptions are a
proposal to carry into the server's code.
"""

import copy
from typing import Any, cast

from pydantic import Field

from probelauf._model import Model
from probelauf.core.adapters import ToolSpec
from probelauf.optimizing.exceptions import OptimizeError, ProposalError
from probelauf.project.config import AgentConfig, OptimizeSettings


class Prompts(Model):
    """The system prompt and the tool descriptions the agent shows the model.

    Attributes:
        system_prompt (str): The system prompt.
        tool_descriptions (dict[str, str]): Tool name to the description the model reads,
            for every tool the environment describes.
    """

    system_prompt: str = Field(min_length=1)
    tool_descriptions: dict[str, str] = {}


def read_prompts(config: AgentConfig, settings: OptimizeSettings, tools: list[ToolSpec]) -> Prompts:
    """Read the prompts of an agent config.

    Args:
        config (AgentConfig): The config.
        settings (OptimizeSettings): Names the config's keys.
        tools (list[ToolSpec]): The environment's tools with the server's descriptions,
            empty if the environment can't describe itself.

    Returns:
        Prompts: The config's system prompt, and per tool the config's override or else the
        server's description.

    Raises:
        OptimizeError: The system prompt is missing or empty, or the overrides aren't a
            mapping from tool names the environment knows to strings.
    """
    prompt = config.data.get(settings.system_prompt_field)
    if not isinstance(prompt, str) or not prompt.strip():
        raise OptimizeError(
            f"config {config.name!r}: `{settings.system_prompt_field}` must be a non-empty "
            "string; set `system_prompt_field` under [optimize] in probelauf.toml if the "
            "system prompt is under another key"
        )
    descriptions = {t.name: t.description for t in tools}
    overrides = _overrides(config, settings)
    unknown = sorted(set(overrides) - set(descriptions))
    if unknown:
        raise OptimizeError(
            f"config {config.name!r}: `{settings.tool_descriptions_field}` names tool(s) the "
            f"environment doesn't describe: {', '.join(unknown)}"
        )
    return Prompts(system_prompt=prompt, tool_descriptions=descriptions | overrides)


def apply_prompts(
    config: AgentConfig,
    prompts: Prompts,
    settings: OptimizeSettings,
    tools: list[ToolSpec],
    name: str,
) -> AgentConfig:
    """Return a copy of the config with other prompts.

    Only descriptions that differ from the server's are written as overrides; the key is
    left out when none do. Every other key of the config stays as it is.

    Args:
        config (AgentConfig): The config to start from.
        prompts (Prompts): The new prompts.
        settings (OptimizeSettings): Names the config's keys.
        tools (list[ToolSpec]): The environment's tools with the server's descriptions.
        name (str): Name of the new config.

    Returns:
        AgentConfig: The new config, in memory.

    Raises:
        ProposalError: ``prompts`` names a tool the environment doesn't describe, has an
            empty description, or changes descriptions although the agent can't override
            them (``tool_descriptions_field`` is unset).
    """
    server = {t.name: t.description for t in tools}
    unknown = sorted(set(prompts.tool_descriptions) - set(server))
    if unknown:
        raise ProposalError(f"unknown tool(s): {', '.join(unknown)}")
    empty = sorted(n for n, d in prompts.tool_descriptions.items() if not d.strip())
    if empty:
        raise ProposalError(f"empty description for tool(s): {', '.join(empty)}")
    overrides = {n: d for n, d in sorted(prompts.tool_descriptions.items()) if d != server.get(n)}
    data = copy.deepcopy(config.data)
    data[settings.system_prompt_field] = prompts.system_prompt
    field = settings.tool_descriptions_field
    if field is None:
        if overrides:
            raise ProposalError(
                "tool descriptions changed, but the agent can't override them "
                "(`tool_descriptions_field` is unset under [optimize])"
            )
    elif overrides:
        data[field] = overrides
    else:
        data.pop(field, None)
    return AgentConfig.from_data(name, data)


def _overrides(config: AgentConfig, settings: OptimizeSettings) -> dict[str, str]:
    """The config's description overrides, checked to map names to strings."""
    field = settings.tool_descriptions_field
    if field is None:
        return {}
    raw: object = config.data.get(field) or {}
    if not isinstance(raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in cast(dict[Any, Any], raw).items()
    ):
        raise OptimizeError(f"config {config.name!r}: `{field}` must map tool names to strings")
    return dict(cast(dict[str, str], raw))
