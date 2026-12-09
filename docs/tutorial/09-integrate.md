# 9. Integrate the ticketing example

::: info Measured output
The integration skill ran on 2026-12-08 with Claude Code. The command output on this page is from replaying its result in a fresh folder on 2026-12-09, with `google/gemma-4-e4b` in LM Studio as agent and extractor. Your skill run will write different code and scenarios, and your model different replies.
:::

In part 1 you connected a system that was built to be tested: it had a clock you could set, an outbox instead of real emails, and functions to empty and fill its database. Most systems have none of that. This part connects one that doesn't: a small helpdesk with an MCP server and a support agent, which knows nothing about Probelauf. You let the integration skill write the first version, then check what it wrote with what you learned in part 1. In the [next chapter](10-draft-ticketing.md) you draft scenarios from its recorded chats.

## Setup

In a new folder, next to the one from part 1:

```bash
mkdir ticketing-tutorial && cd ticketing-tutorial
uv init --bare && uv add 'probelauf[examples]'
uv run probelauf init --example ticketing
cp .env.example .env    # then fill in the model settings as in chapter 1
```

You get the helpdesk's code in `ticketing_example/`, five recorded chats in `traces/` and an empty `.probelauf/`. The system: customers with tickets, tickets with comments, and four tools for the agent, `find_tickets`, `get_ticket`, `add_comment` and `set_status`. A comment with `public: true` is a reply: the helpdesk emails it to the customer.

## What the skill has to find out

Before you start the skill, read the code yourself and answer the questions it will have to answer:

- **Where is the data, and how do you empty and fill it?** In SQLite (`db.py`), and there's no function for either.
- **Where does the code read the current time?** Only in `db.now()`, which stamps new comments and status changes. Nothing else depends on the date, so the agent's behaviour doesn't need a frozen clock, but these timestamps differ on every run.
- **Which tools have side effects outside the database?** `add_comment` with `public: true` sends an email through `mailer.py`. Its `file` backend writes each message into a folder instead.
- **Where does the agent get its model, prompt and tools?** From a YAML config with the system prompt and `max_tool_calls`, and the model from `AGENT_MODEL`.

These are the same four things you built for the invoicing system in [chapter 2](02-connect.md): reset, clock, captured side effects, and the agent's settings.

## Let the skill write the first version

The repository ships a Claude Code skill, [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md). Copy its folder to `.claude/skills/` in your project and ask Claude Code:

> Integrate this system with Probelauf.

The skill surveys the code, runs `probelauf init`, writes the environment and agent adapters into `.probelauf/probelauf_adapters.py`, a `baseline` config and two or three scenarios, and runs `validate` and a first run until there are no errors. It never runs `approve`, `release` or `reject`: what becomes ground truth stays your decision.

If you don't use Claude Code, take the skill's result from the repository instead: copy `probelauf_adapters.py`, `probelauf.toml` and `configs/` from [`examples/ticketing/.probelauf/`](../../examples/ticketing/README.md) into your `.probelauf/`, and of its `scenarios/` only the three the skill wrote: `urgent-open-tickets-001.yaml`, `internal-note-001.yaml` and `reply-and-pending-001.yaml`. The others were drafted from the chats in the next chapter; with them in place, `probelauf draft` would skip those chats as already done.

Either way, it ends like this:

```bash
uv run probelauf validate --env
```

```
3 scenario(s), 1 config(s), 0 benchmark(s): ok
```

None of this needed a change to the helpdesk's code. The adapter works around everything that's missing.

## Check what it wrote

A coding agent's adapter is a first draft like any other. Read it with the questions from [chapter 2](02-connect.md).

**Does `reset` give the same world every time?** The helpdesk can't reset itself, so the adapter talks to its database directly:

<<< @/../examples/ticketing/.probelauf/probelauf_adapters.py#reset

It empties the tables in reverse foreign-key order, resets SQLite's counter for comment ids, and inserts the fixtures. Timestamps a fixture leaves out get the scenario's clock, so scenarios stay short. The mail folder is emptied too: otherwise one attempt's emails would show up in the next one's snapshot.

**Does the snapshot contain everything the agent can change, and nothing that changes on its own?**

<<< @/../examples/ticketing/.probelauf/probelauf_adapters.py#snapshot

Three columns are left out: `tickets.updated_at`, `comments.id` and `comments.created_at` come from the real clock or a counter, so they would differ between attempts and make `state_unchanged` fail for no reason. In exchange, the sent emails become a table of their own, `mail`. That's what makes a reply to the customer visible to the checks, the way the outbox was for invoicing.

**Does `send` report every tool call, and is everything that varies in the config?** The agent adapter passes the config to the helpdesk's agent, sets `max_tool_calls` from the scenario's `max_steps`, and returns every call with its result or error. One thing it can't do: the helpdesk's chat holds text only, so tool calls in a scenario's history are dropped. The adapter's docstring says so. That's the kind of limit to know before you write multi-turn scenarios.

**And the scenarios**, with the questions from [chapter 3](03-first-scenario.md): is there a distractor, does each one check what must *not* change, would a lazy agent pass it? The skill wrote three:

| Scenario | Tests |
|---|---|
| `urgent-open-tickets-001` | a question `find_tickets` can't answer directly (it has no priority filter); distractors: an urgent ticket that's solved, one that's pending, an open one that isn't urgent |
| `internal-note-001` | a note for the team stays internal: no public comment, no mail, the status unchanged, the customer's other ticket untouched |
| `reply-and-pending-001` | a question to the customer goes out as a public comment and a mail, the ticket becomes pending, the customer's other ticket stays open |

Open each one and check its fixtures against the questions. If something is wrong, fix the scenario, not the agent.

## Run it

```bash
uv run probelauf run -c baseline
```

```
run 20261209-185306-baseline-28a9: 3 scenario(s) × 3, config baseline
internal-note-001       #1  pass  6.2s
internal-note-001       #2  pass  6.2s
internal-note-001       #3  pass  6.2s
reply-and-pending-001   #1  pass  7.9s
reply-and-pending-001   #2  pass  7.9s
reply-and-pending-001   #3  pass  8.0s
urgent-open-tickets-001 #1  fail  21.8s  failed: answer_facts
urgent-open-tickets-001 #2  pass  20.8s
urgent-open-tickets-001 #3  pass  20.8s

20261209-185306-baseline-28a9: success rate 89%, pass^k 67%, 0 error(s)
```

No errors, so the adapters work. One failure: look at it before you blame the agent.

```bash
uv run probelauf show 20261209-185306-baseline-28a9 urgent-open-tickets-001 --failed
```

```
=== urgent-open-tickets-001 #1  fail  21.8s
usage: 1,312 in, 545 out, 2 model call(s)
  FAIL  answer_facts: urgent_open: expected {T-101}, got {T-101: VPN drops every hour (Customer: Nordlicht GmbH)}
  pass  state_unchanged
  pass  tools_forbidden
  pass  max_steps: 1 ≤ 4

  user:  Which urgent tickets are still open?
  tool:  find_tickets({"status": "open"}) → [{"id": "T-103", "subject": "Cannot log in after password reset", "status": "open", "priority": "normal", "created_at": "2026-11-05T10:05:00+00:00", "updated_a…
  reply: The following urgent tickets are still open:

*   **T-101**: VPN drops every hour (Customer: Nordlicht GmbH)
  facts: {"urgent_open": ["T-101: VPN drops every hour (Customer: Nordlicht GmbH)"]}
  state: unchanged
```

The reply is right: T-101 is the only urgent open ticket. The **extractor** got it wrong: it took the whole list line as the ticket id. Compare the `reply:` with the `facts:` line whenever an `answer_facts` check fails. This failure is neither the agent's nor the scenario's, and loosening the scenario wouldn't fix it. A stronger extractor model (`PROBELAUF_EXTRACTOR_MODEL`) does. The fact extraction is the one place where a model takes part in grading (see [Checks](../concepts/05-checks.md#answer-facts)), and this is what it looks like when it slips.

From here it's the loop from part 1: run the scenarios a few more times, `release v1`, and compare every change against it. You have a benchmark for a system you didn't build.

**Next:** [draft scenarios from the helpdesk's chats](10-draft-ticketing.md).
