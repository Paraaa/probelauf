"""Constants of the top-level modules."""

CLAUDE_CODE_COMMAND = "claude"
"""The Claude Code executable that :class:`~probelauf.llm.ClaudeCodeCompleter` starts."""

CLAUDE_CODE_DEFAULT_MODEL = "sonnet"
"""Model alias for the ``claude-code`` backend when ``<prefix>MODEL`` isn't set.

Not the largest model, so a run doesn't use up the plan's limits.
"""

CLAUDE_CODE_TIMEOUT = 600.0
"""Seconds one ``claude -p`` call may take before it counts as failed."""

CLAUDE_CODE_FLAGS = (
    "--print",
    "--output-format",
    "json",
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-session-persistence",
)
"""Flags of every call: headless, JSON output, no tools, MCP servers, skills or saved session.

Without tools and in an empty working directory, the model sees only the prompt.
"""
