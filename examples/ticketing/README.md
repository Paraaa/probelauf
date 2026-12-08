# Ticketing example

A small helpdesk: an MCP server for support tickets and a support agent that the support team chats with. It's the second example system of Probelauf, and unlike the [invoicing example](../invoicing/README.md) it wasn't built to be tested: no reset hook, no settable clock, real timestamps and autoincrement ids, and emails that leave the system. The Probelauf adapter was written by the [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md) skill; tutorial part 2 retraces that.

## Data model

| Table | Columns |
|---|---|
| `customers` | `id`, `name`, `email`, `plan` (`basic` or `business`) |
| `tickets` | `id`, `customer_id`, `subject`, `status` (`open`, `pending`, `solved`, `closed`), `priority` (`low`, `normal`, `urgent`), `created_at`, `updated_at` |
| `comments` | `id` (autoincrement), `ticket_id`, `author`, `body`, `public`, `created_at` |

Timestamps of new comments and status changes come from the real clock (`db.now()`).

## Tools

| Tool | What it does |
|---|---|
| `find_tickets(customer?, status?)` | tickets, newest first, filtered by part of the customer's name or email and by status |
| `get_ticket(ticket_id)` | one ticket with its customer and all comments |
| `add_comment(ticket_id, body, public?)` | an internal note, or with `public: true` a reply that is emailed to the customer |
| `set_status(ticket_id, status)` | changes the status; a closed ticket can't be changed |

## Email

Public comments are sent by [`mailer.py`](src/ticketing_example/mailer.py). `TICKETING_MAIL_BACKEND=smtp` (the default) sends through `TICKETING_SMTP_HOST`; `TICKETING_MAIL_BACKEND=file` writes each message as a JSON file into `TICKETING_MAIL_DIR`, for development without a mail server.

## Running it

```bash
TICKETING_MAIL_BACKEND=file TICKETING_MAIL_DIR=/tmp/helpdesk-mail \
  uv run ticketing-server --db /tmp/helpdesk.db --demo     # http://127.0.0.1:8766/mcp
uv run ticketing-agent "Which tickets of Nordlicht are still open?"
```

The agent reads `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `AGENT_MODEL` from the environment or the nearest `.env`, and an optional YAML config (`--config`) with `model`, `system_prompt`, `temperature` and `max_tool_calls`. Its default rules are in `DEFAULT_SYSTEM_PROMPT` in [`agent.py`](src/ticketing_example/agent.py).

## Running with Probelauf

`.probelauf/` was written by the [`probelauf-integrate`](../../skills/probelauf-integrate/SKILL.md) skill on 2026-12-08, following it step by step:

```
.probelauf/
  probelauf.toml          adapters, k = 3, [draft] traces_dir = "../traces"
  probelauf_adapters.py   environment and agent adapter
  configs/baseline.yaml   the agent's default prompt, spelled out
  scenarios/              three scenarios
traces/                   five recorded chats in Probelauf's trace format
```

What the skill found in the system, and how the adapter handles it, without changing the system's code:

| The system | The adapter |
|---|---|
| no helper to start the server in the background | starts `ticketing_example.server` as a subprocess on a free port, with its own database, and waits until it listens |
| no reset or seed function | empties the three tables and `sqlite_sequence`, inserts the fixtures in foreign-key order, rejects unknown tables and columns |
| real timestamps and autoincrement ids on writes | leaves `tickets.updated_at`, `comments.id` and `comments.created_at` out of the snapshot; timestamps a fixture omits get the scenario's clock |
| public comments are emailed | sets `TICKETING_MAIL_BACKEND=file` for the server and adds the sent messages to the snapshot as a `mail` table |
| the agent's chat holds text only | passes the text of a scenario's history and drops its tool calls |
| the step limit is `max_tool_calls` in the agent's config | sets it per scenario from `max_steps` |

### Scenarios

| Scenario | Tests |
|---|---|
| `urgent-open-tickets-001` | a question the tools can't answer directly (`find_tickets` has no priority filter); distractors: an urgent ticket that's solved, an urgent one that's pending, an open one that isn't urgent |
| `internal-note-001` | a note for the team stays internal: no public comment, no mail, the status unchanged, the customer's other ticket untouched |
| `reply-and-pending-001` | a question to the customer goes out as a public comment and a mail, the ticket becomes pending, the customer's other ticket stays open |

```bash
uv run probelauf validate --env
uv run probelauf run -c baseline
```

**Observed results:** on 2026-12-08 with `google/gemma-4-e4b` in LM Studio as agent and extractor, k=3: 8 of 9 attempts passed, pass^k 67%. `internal-note-001` and `reply-and-pending-001` passed every repeat. `urgent-open-tickets-001` passed 2 of 3, and the one failure isn't the agent's: its reply was right, but the extractor read the list line `**T-101**: VPN drops every hour (Customer: Nordlicht GmbH)` as the identifier. Before a fix in Probelauf's extractor prompt, that happened in every repeat; a stronger extractor model avoids it.

### Drafting from the traces

`traces/` holds five chats with feedback, one of them without consent. `probelauf draft` doesn't work on them yet: the scaffold builds fixture rows from the tool results in a trace, and it expects them to look like table rows. `get_ticket` returns a nested view instead (the customer without its id inside the ticket, comments without `ticket_id`), so the rows it derives are incomplete and the fixtures fail to load. A hook in the environment that turns a tool result into rows is planned.

## Tests

```bash
uv run pytest examples/ticketing
```
