# 9. Integrate the ticketing example

::: warning Draft
The ticketing example exists, and the integration below ran on 2026-12-08 (step 8 of the plan). This page is still an outline: the prose follows in step 10. The finished integration is in [`examples/ticketing/`](../../examples/ticketing/README.md#running-with-probelauf).
:::

In part 1 you connected a system that was built to be tested. This chapter connects one that wasn't: a small ticketing system with an MCP server and a support agent, and no adapter, no reset hook and no idea of Probelauf. You let the integration skill write the first version, then check what it wrote with what you learned in part 1.

## Setup

```bash
mkdir ticketing-tutorial && cd ticketing-tutorial
uv add 'probelauf[examples]'
uv run probelauf init --example ticketing
```

Read the system's code before anything else. Write down, as the skill will have to find out:

- Where is the data, and how do you empty and fill it?
- Where does the code read the current time?
- Which tools have side effects outside the database?
- Where does the agent get its model, prompt and tools from?

For the helpdesk, the answers are: SQLite, with no function to empty or fill it; only in `db.now()`, which stamps writes, while nothing else depends on the date; public comments send email through `mailer.py`, which a `file` backend can redirect; and a YAML config with the prompt, `max_tool_calls` and `AGENT_MODEL` from `.env`.

## Let the skill do the first draft

The repository ships a Claude Code skill, [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md). Copy it to `.claude/skills/` in this folder and ask Claude Code to integrate the system with Probelauf. The skill surveys the code, runs `probelauf init`, writes the environment and agent adapters, a baseline config and two or three scenarios, and runs `validate` and a draft run until there are no errors.

It never runs `approve`, `release` or `reject`. Those stay with you.

What it should end with:

```bash
uv run probelauf validate --env
uv run probelauf run -c baseline
```

```
3 scenario(s), 1 config(s), 0 benchmark(s): ok
```

On the reference run, the skill's adapter starts the server as a subprocess on a free port, empties and fills the tables itself, leaves the real timestamps and the comment ids out of the snapshot, captures the emails as a `mail` table, and passes only the text of a scenario's history, because the agent's chat has no tool calls. None of it needed a change to the system's code.

## Check what it wrote

Go through the adapter with the questions from [chapter 2](02-connect.md):

- Does `reset` give the same world every time, including the clock?
- Does the snapshot contain everything the agent can change, and nothing that changes on its own (autoincrement ids, timestamps from the real clock)?
- Does `send` report every tool call, including failed ones?
- Is everything that varies between agent variants in the config?

And the scenarios with the questions from [chapter 3](03-first-scenario.md) and [chapter 5](05-drafting.md): is there a distractor, does it check what must *not* change, would a lazy agent pass it?

Fix what's wrong. Then run the scenarios a few times (`-k 3`), release `v1` and you have a benchmark for a system you didn't build.

One failure on the reference run was neither the agent's nor the scenario's: the agent listed the urgent tickets correctly as `**T-101**: VPN drops every hour (Customer: Nordlicht GmbH)`, and the extractor read the whole line as the ticket id. `show` makes that visible: compare the reply with the `facts:` line before you blame the agent. (A fix in Probelauf's extractor prompt made this rarer, from 3 of 3 repeats to 1 of 3 with `gemma-4-e4b`; a stronger extractor model avoids it.)

Drafting from the helpdesk's traces doesn't work yet: its `get_ticket` returns a nested view, from which Probelauf can't rebuild table rows. Until the environment can convert tool results itself, write the helpdesk's scenarios by hand.

## Your own system

That's the whole procedure. For your own agent, start with `probelauf init` in its repository, or with the skill, and keep [Integrating your own system](../concepts/11-integrating.md) open next to it.
