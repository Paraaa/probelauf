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

## Tests

```bash
uv run pytest examples/ticketing
```
