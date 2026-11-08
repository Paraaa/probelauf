# Invoicing example

A small invoicing system: customers, invoices, payment tracking and payment reminders, exposed as an MCP server. It's the first system under test for Probelauf.

## Data model

SQLite, schema in [`db.py`](src/invoicing_example/db.py). Dates are ISO 8601 text.

| Table | Columns |
|---|---|
| `customers` | `id` (PK), `name`, `email` |
| `invoices` | `id` (PK), `customer_id` → `customers.id`, `date`, `due_date`, `amount_cents` (default 0), `currency` (default `EUR`), `status` (`open` / `paid` / `cancelled`), `paid_at` |
| `outbox` | `id` (autoincrement), `kind`, `payload` (JSON), `created_at` |
| `_probelauf_clock` | `now` (at most one row) |

## Tools

| Tool | What it does | Annotation |
|---|---|---|
| `get_current_date()` | Today's date, `YYYY-MM-DD` | read-only |
| `find_customers(name)` | Case-insensitive substring match on the name | read-only |
| `get_customer(customer_id)` | One customer, error if unknown | read-only |
| `get_invoices(customer_id, date_from?, date_to?, status?)` | A customer's invoices, filtered by invoice date (inclusive) and status | read-only |
| `mark_invoice_paid(invoice_id)` | `open` → `paid`, sets `paid_at` to now; error if not open | destructive |
| `send_reminder(invoice_id)` | Queues a reminder in the `outbox`; error if not open | destructive |

The tool descriptions are deliberately plain. They're part of what gets tested: a change to a description is a change to the system under test.

## Clock and outbox: the pattern your real system needs

To grade an agent deterministically, every run has to start from the same world and leave behind something you can inspect. Two things normally get in the way: time, and side effects.

- **Clock.** "Invoices from the past three months" means something different every day. The server never reads the system clock directly. It calls `db.now()`, which returns the row in `_probelauf_clock` if there is one and the real UTC time otherwise. Probelauf sets that row to the scenario's `clock` on every reset, so "today" is always the same for a given scenario, and so is every `paid_at` and `created_at`.
- **Outbox.** Sending a reminder would normally email a customer. Here it inserts a row into `outbox` instead. Nothing leaves the system, and the grader can see exactly what the agent *would have* sent: a scenario can forbid `send_reminder`, or require exactly one reminder for one invoice.

In your own system, this usually means injecting a clock (a config value, an env var or `libfaketime`) and switching email, payments and third-party APIs to a capture mode during tests.

The server opens a fresh database connection per tool call, so a reset done by another process is visible on the next call. That's what lets Probelauf keep one server running for a whole run and reset it in place between scenarios.

## Running the server

```bash
uv sync
uv run invoicing-server --db /tmp/invoicing.db --port 8765 --demo
```

`--demo` replaces the database contents with a small demo dataset (three customers, six invoices) and freezes the clock at `2026-10-14T09:30:00Z`. Without it, the server uses whatever is in the database. The MCP endpoint is `http://127.0.0.1:8765/mcp` (streamable HTTP).

## Tests

```bash
uv run pytest examples/invoicing/tests
```

The server tests start `invoicing-server` on a free port and call every tool through a real MCP client.
