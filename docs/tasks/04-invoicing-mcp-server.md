# 04 — Invoicing MCP server

**Goal:** A small, realistic invoicing system exposed as an MCP server, with controllable state and clock.

**Depends on:** 01

## Scope

Workspace member `examples/invoicing/`, package `invoicing_example`. Dependencies: `mcp`, `openai`, `probelauf` (workspace).

### `db.py`: schema and state control

| Table | Columns |
|---|---|
| `customers` | `id` TEXT PK, `name`, `email` |
| `invoices` | `id` TEXT PK, `customer_id` FK, `date`, `due_date`, `amount_cents` INT, `currency`, `status` (`open`/`paid`/`cancelled`), `paid_at` NULL |
| `outbox` | `id` INT autoincrement, `kind`, `payload` JSON, `created_at` |
| `_probelauf_clock` | `now` (single row, optional) |

Functions:
- `connect(path)`
- `create_schema(conn)`
- `clear(conn)`
- `seed(conn, fixtures: dict[str, list[dict]])`: unknown table or column → error
- `set_clock(conn, now)`
- `now(conn)`: returns the clock row if set, else real UTC time

### `server.py`: FastMCP, streamable HTTP

| Tool | Behaviour | Annotations |
|---|---|---|
| `get_current_date()` | today's date from `now()` | read-only |
| `find_customers(name)` | case-insensitive substring match | read-only |
| `get_customer(customer_id)` | single customer or error | read-only |
| `get_invoices(customer_id, date_from?, date_to?, status?)` | filters by invoice `date`, inclusive bounds | read-only |
| `mark_invoice_paid(invoice_id)` | `open` → `paid`, `paid_at = now()`; error if not open | destructive |
| `send_reminder(invoice_id)` | writes `{kind: "reminder", invoice_id, customer_id}` to `outbox`; error if not open | destructive |

- The server reads the DB per request, so in-place resets are visible immediately.
- Entry point: `invoicing-server --db PATH --port PORT [--demo]`. `--demo` seeds a small demo dataset for manual testing.
- Tool descriptions are plain and realistic. They're part of what gets tested, so they shouldn't be over-engineered.

### `examples/invoicing/README.md`

- domain, tables and tools
- how the clock and outbox work, and why: "this is the pattern your real system needs"
- how to run the server

## Out of scope

Auth, payments as a separate table, multi-currency logic, `cancel_invoice`.

## Done when

Tests in `examples/invoicing/tests/` start the server on a free port and call each tool through an MCP client against seeded data. They verify:
- date filtering is inclusive
- `get_current_date` follows `set_clock`
- `mark_invoice_paid` and `send_reminder` reject non-open invoices
- `send_reminder` writes to `outbox` only
