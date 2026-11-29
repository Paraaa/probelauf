# 9. Integrate the ticketing example

::: warning Draft
The ticketing example is step 8 of the plan and doesn't exist yet. This page is an outline; its commands and findings come from that step.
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

## Let the skill do the first draft

The repository ships a Claude Code skill, [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md). Copy it to `.claude/skills/` in this folder and ask Claude Code to integrate the system with Probelauf. The skill surveys the code, runs `probelauf init`, writes the environment and agent adapters, a baseline config and two or three scenarios, and runs `validate` and a draft run until there are no errors.

It never runs `approve`, `release` or `reject`. Those stay with you.

## Check what it wrote

Go through the adapter with the questions from [chapter 2](02-connect.md):

- Does `reset` give the same world every time, including the clock?
- Does the snapshot contain everything the agent can change, and nothing that changes on its own (autoincrement ids, timestamps from the real clock)?
- Does `send` report every tool call, including failed ones?
- Is everything that varies between agent variants in the config?

And the scenarios with the questions from [chapter 3](03-first-scenario.md) and [chapter 5](05-drafting.md): is there a distractor, does it check what must *not* change, would a lazy agent pass it?

Fix what's wrong. Then run the scenarios a few times (`-k 3`), release `v1` and you have a benchmark for a system you didn't build.

## Your own system

That's the whole procedure. For your own agent, start with `probelauf init` in its repository, or with the skill, and keep [Integrating your own system](../concepts/11-integrating.md) open next to it.
