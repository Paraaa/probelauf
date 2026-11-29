"""Constants of the core: scenario format."""

SCENARIO_ID_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
"""Allowed scenario ids: lowercase kebab-case."""

SCENARIO_ID_MAX_LENGTH = 100
"""Longest scenario id, so that transcript file names stay within file system limits."""

INACTION_WARNING = (
    "an agent that does nothing passes; add answer_facts (e.g. declined: true), "
    "or an end_state the agent has to bring about"
)
"""Why a scenario that :attr:`~probelauf.core.scenario.Scenario.passes_inaction` is weak."""
