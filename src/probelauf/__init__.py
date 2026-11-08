"""Probelauf: trial runs for your agents before they meet real users."""

from importlib.metadata import version as _version

from probelauf.adapters import (
    AgentTurn,
    AgentUnderTest,
    Environment,
    McpServer,
    Snapshot,
    ToolCall,
)
from probelauf.scenario import (
    Expected,
    Scenario,
    ScenarioError,
    StatePredicate,
    UserSpec,
    content_hash,
    load_scenario,
    load_scenarios,
)

__version__ = _version("probelauf")

__all__ = [
    "AgentTurn",
    "AgentUnderTest",
    "Environment",
    "McpServer",
    "Snapshot",
    "ToolCall",
    "Expected",
    "Scenario",
    "ScenarioError",
    "StatePredicate",
    "UserSpec",
    "__version__",
    "content_hash",
    "load_scenario",
    "load_scenarios",
]
