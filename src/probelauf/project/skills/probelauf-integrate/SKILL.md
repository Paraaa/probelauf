---
name: probelauf-integrate
description: Connects a system under test to Probelauf, the regression-testing harness for tool-using LLM agents. Reads the system's code, creates .probelauf/ with `probelauf init`, writes the Environment and AgentUnderTest adapters, a baseline config and first scenarios, and checks them with `probelauf validate` and a draft run. Use when the user wants to test their own agent with Probelauf, or mentions integrating a system, Probelauf adapters, .probelauf/ or `probelauf init`.
---

# Integrate a system with Probelauf

Goal: `probelauf run -c baseline` works against the user's real system, with no `error` results. Whether the agent passes is not your goal: failures are findings.

## Rules

- **The user decides what becomes ground truth.** Run `probelauf approve` or `probelauf reject` only after going through that draft with the user and hearing their decision for it, never on your own judgment. Never run `probelauf release`: the user decides what gets frozen.
- **Never weaken a scenario's expectations to make the agent pass.** Change a scenario only if it's wrong about the system.
- **The agent's code doesn't import `probelauf`.** Only the adapters do, and only `from probelauf import ...`.
- **Never touch production data.** `reset()` empties the data store before every attempt. Connect the adapters only to a local or separate test store, never to the one the user's settings point at by default without checking what it is. If you can't tell whether a store holds real data, ask before the first run. Make `reset()` refuse any other store.
- **Test hooks need consent.** If the system can't be reset, seeded or given a frozen clock, propose the smallest hook and ask before changing the system's code.

## Workflow

Copy this checklist and tick it off:

```
- [ ] 1. Survey the system
- [ ] 2. probelauf init
- [ ] 3. Environment adapter
- [ ] 4. Agent adapter
- [ ] 5. Baseline config
- [ ] 6. Two or three real scenarios
- [ ] 7. Validate and draft-run until there are no errors
- [ ] 8. Hand over
```

1. **Survey.** Find the data store and how to empty and seed it, every place that reads "now", side effects (emails, payments, external APIs), the tools the agent calls (MCP servers or functions), and the agent's entry point and settings (model, system prompt, temperature). Tell the user in a few lines what you found, and ask only what the code can't answer.
2. **Create the project** at the repository root: `uv run probelauf init` (or `probelauf init` if it's installed differently). If `.probelauf/` already exists, read it and continue from there. `init` writes `probelauf.toml`, a `baseline` config, empty `scenarios/` and `traces/` folders and `probelauf_adapters.py` with the adapters to fill in. Then run `probelauf validate` once: the skeleton passes, so later errors are yours.
3. **Environment adapter** in `.probelauf/probelauf_adapters.py`, or a module in the user's package with `probelauf.toml` pointing at it. Fill in every `TODO`. The contract is in [REFERENCE.md](REFERENCE.md#environment).
4. **Agent adapter.** `send()` starts from a fresh context, puts `history` (including its tool calls, in the agent's own message format) before the message, stops after `max_steps` tool calls, and returns the reply and every tool call with its result or error. Report `Usage` if the agent sees token counts. See [REFERENCE.md](REFERENCE.md#agent).
5. **Baseline config** in `.probelauf/configs/baseline.yaml`: what varies between agent variants (model, prompt, settings), passed to `make_agent` as a dict. Write the system prompt out in full, even if the agent has a built-in default: the config's hash is recorded with every run, and `probelauf draft` reads this config as the policy that defines correct behaviour.
6. **Scenarios.** Write two or three scenarios into `.probelauf/scenarios/` in the shape of the system's real data, each with a distractor, a frozen `clock` and at least one of `state_unchanged`, `end_state` or `answer_facts`. `answer_facts` needs the fact extractor, which runs on Claude Code unless `[models.extractor]` in `probelauf.toml` says otherwise. Mix a read-only case and a case that changes state.
7. **Check:**

   ```bash
   uv run probelauf validate --env      # --env only if the environment implements describe() and call_tool()
   uv run probelauf run -c baseline -k 1
   uv run probelauf show RUN --failed   # RUN: the id printed at the end of the run
   ```

   `error` results are adapter or setup bugs, the error type says where (`ResetError`, `SnapshotError`, `AgentError`, `GradingError`): fix them. `fail` is usually the agent's behaviour: read the transcript, and change the scenario only if it's wrong about the system. If an `answer_facts` check fails although the reply is right, compare the reply with the `facts:` line: the extractor misread it (e.g. a whole list line instead of the id). Don't loosen the scenario; report it in the hand-over, with the reply and the facts. Then run with the default k.
8. **Hand over.** Summarize what you built, which hooks you added, every remaining `TODO`, and each scenario's result. Suggest the next steps without running them: review the scenarios, `probelauf release v1`, record a baseline run, and compare changes with `probelauf compare baseline@v1 candidate@v1`.

## When something doesn't fit

- **No MCP server:** `mcp_servers()` returns `[]`, and the agent adapter calls the system the way the agent normally does.
- **The state lives in several stores:** `snapshot()` returns one table per store or entity; leave out volatile fields such as generated ids and timestamps.
- **The agent can't take a history:** support single-turn scenarios only, and say so in the hand-over.
- **The agent's history is text only** (a chat without tool calls): pass the messages' text and drop their `tool_calls`; say so in the adapter's docstring and the hand-over.
- **Tools return joined views, not table rows** (an embedded customer without its id, child records without the parent's id) and the environment implements `describe()`: implement `fixtures_from_calls` too, or `probelauf draft` builds rows that can't be seeded. Check it by seeding the fixtures it builds from each trace in `traces/` and calling the trace's read tools again: they must return what was recorded. See [REFERENCE.md](REFERENCE.md#environment).
- **Writes stamp the real time or a counter** (`created_at`, autoincrement ids) and nothing reads "now" otherwise: no clock hook is needed. Leave those columns out of the snapshot, and fill timestamps a fixture omits from `scenario.clock`.
