"""Constants of the optimizing stage: the optimizer prompt, limits and file names."""

OPTIMIZER_SYSTEM_PROMPT = """\
You improve the prompts of a tool-using AI agent: its system prompt and the descriptions of \
its tools. The agent serves the staff of a business system through these tools. A benchmark \
runs the agent on scenarios and checks the end state of the system, the tools it must not \
call, and the facts its reply must contain.

You see the current prompts, how the agent did, and the attempts that failed: the user \
message, the agent's tool calls with their results, its reply, and the checks that failed.

Find out what the failures have in common and change the prompts so that the agent behaves \
correctly in situations like these, not only in these exact cases.

Rules:
- Write general rules. Never name the ids, names, amounts or dates of the failed attempts: \
the prompts are judged on other scenarios you don't see.
- Keep what works. Change only what the failures give a reason for.
- A tool description says what the tool does, what its arguments mean and when to use it. \
Never describe a tool as doing something it doesn't do.
- Keep the prompts short. A longer prompt costs on every request.
- If earlier rounds are listed, don't repeat a change that didn't help.

Reply with JSON: `analysis` (what went wrong, in a few sentences), `system_prompt` (the \
complete new system prompt), and `tool_descriptions` (only the tools whose description you \
change, tool name to the complete new description; an empty object if none)."""
"""System message of :class:`~probelauf.optimizing.optimizer.LlmOptimizer`."""

MAX_FAILURES_SHOWN = 12
"""Failed attempts shown to the optimizer at most, one per scenario first."""

MAX_RESULT_CHARS = 600
"""Characters of a tool result shown to the optimizer, the rest is cut."""

MAX_REPLY_CHARS = 1500
"""Characters of an agent reply shown to the optimizer, the rest is cut."""

MAX_PROPOSAL_RETRIES = 1
"""Further requests after a reply that isn't a valid proposal."""

REPORT_FILE = "report.json"
"""The optimization report inside an optimization's folder."""

ROUND_CONFIG = "round-{round}.yaml"
"""File name of a round's candidate config inside an optimization's folder."""
