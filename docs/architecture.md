# Architecture

How the code in `src/probelauf/` is organised. For what the parts do, read the [concept pages](concepts/); for why they are built this way, see [Decisions](decisions.md).

## Modules

Everything lives in `src/probelauf/`, one flat module per concern. The public API is re-exported from `probelauf`.

| Module | Role |
|---|---|
| `_model.py` | The private base of every pydantic model: unknown fields rejected, frozen |
| `toolcall.py` | `ToolCall`, the one shape of a tool call everywhere |
| `scenario.py` | The scenario model, loading YAML, the content hash |
| `adapters.py` | The two protocols you implement, plus `McpServer`, `AgentTurn`, `Snapshot` |
| `config.py` | Finding and loading `.probelauf/probelauf.toml`, adapter factories, agent configs |
| `run.py` | The runner: setup, then reset → send → snapshot → grade per repeat, then teardown |
| `grade.py` | The hard checks and the snapshot diff |
| `extract.py` | Fact extraction for `answer_facts` |
| `store.py` | Benchmarks and runs on disk |
| `compare.py` | Comparing two runs, metrics, the gate |
| `report.py` | The text report for `compare` and `gate` |
| `cli.py` | The `probelauf` command |

Drafting from traces adds `trace.py`, `cut.py`, `scaffold.py`, `draft.py`, `truth.py`, `drafting.py`, `review.py` and `llm.py`; see [Drafting from traces](concepts/12-drafting.md#in-the-code).

## Flow

```
cli ──► config (project, adapters) ──► run ──► adapters (your code)
                                        │
                                        ├──► grade ──► extract
                                        └──► store (results, transcripts)

cli ──► store (load runs) ──► compare ──► report
```

## What is deterministic and what isn't

| Part | Deterministic? |
|---|---|
| The agent | No. That's why every scenario runs k times. |
| The environment | Yes: reset, seeded fixtures, frozen clock, side effects captured in an outbox. |
| Hard checks (state, tools, steps) | Yes, plain code. |
| Fact extraction | An LLM reads the reply, at temperature 0, without seeing the expected values. Code does the comparison. |
| Compare and gate | Yes, plain code over stored results. |
