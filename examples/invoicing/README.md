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

## Running the agent

[`agent.py`](src/invoicing_example/agent.py) is a small support agent: the OpenAI Chat Completions API with a hand-written tool loop over an MCP client. It doesn't import Probelauf. Any OpenAI-compatible server works (OpenAI, Ollama, vLLM, LM Studio).

```bash
cp .env.example .env            # in the repo root; set OPENAI_BASE_URL, OPENAI_API_KEY, AGENT_MODEL
uv run invoicing-server --db /tmp/invoicing.db --demo &
uv run invoicing-agent "Which invoices of Mark Weber are unpaid?"
```

It prints every tool call with its result, then the reply. Options: `--server URL` (default `http://127.0.0.1:8765/mcp`), `--config PATH` (default [`.probelauf/configs/baseline.yaml`](.probelauf/configs/baseline.yaml)) and `--max-steps N` (default 10).

An agent config has these keys:

| Key | Meaning |
|---|---|
| `model` | Model name. Falls back to `AGENT_MODEL`. |
| `system_prompt` | System message. |
| `temperature` | Default `0.0`. |
| `tool_description_overrides` | Tool name → replacement description, to test description changes without touching the server. |

The tool loop:
- calls the model, executes its tool calls through MCP, appends the results and repeats until the model replies with text
- passes tool errors (unknown customer, invoice not open, invalid arguments) back to the model as `Error: ...`, so it can react
- stops after `max_steps` tool calls. Tool calls beyond the budget aren't executed. The model then gets one last turn with tools disabled, so it can still answer with what it found. If that turn has no text, the reply is the last text the model wrote, or `[max_steps reached]`.

**Local model.** Tested with `google/gemma-4-e4b` in LM Studio:

```bash
OPENAI_BASE_URL=http://127.0.0.1:1234/v1
OPENAI_API_KEY=lm-studio
AGENT_MODEL=google/gemma-4-e4b
```

On the demo data it answers the "past three months" question correctly: it calls `get_current_date`, filters by date and ignores the out-of-window invoice. It also asks which customer is meant when "Weber" matches two, and it reports tool errors instead of retrying. A turn takes about 10–20 s. With Ollama, use `OPENAI_BASE_URL=http://localhost:11434/v1` and a model with reliable tool calling.

## Running with Probelauf

[`probelauf_adapter.py`](src/invoicing_example/probelauf_adapter.py) connects the server and the agent to Probelauf. Everything else Probelauf needs lives in [`.probelauf/`](.probelauf/), apart from the example's own code:

```
.probelauf/
  probelauf.toml     adapters and run settings
  configs/           agent configs (baseline.yaml)
  scenarios/         scenario YAML files
  benchmarks/        released benchmarks (task 07)
  runs/              run results (gitignored)
```

[`probelauf.toml`](.probelauf/probelauf.toml) points at the two factories:

```toml
[adapters]
environment = "invoicing_example.probelauf_adapter:make_environment"
agent       = "invoicing_example.probelauf_adapter:make_agent"
```

- **`InvoicingEnvironment`** starts one `invoicing-server` on a temporary database and a free port for the whole run. Between scenarios it resets the database in place: `clear`, then `seed(scenario.fixtures)`, then `set_clock(scenario.clock)`. Its snapshot holds `customers`, `invoices` and `outbox`, sorted by id, with `outbox.id` left out and the JSON `outbox.payload` flattened into the row, so a reminder shows up as `{kind: reminder, invoice_id, customer_id, created_at}` and `end_state` can match on `invoice_id`. Its version is the last git commit that touched the example's code (everything in `examples/invoicing/` except `.probelauf/`), with `-dirty` if that code has uncommitted changes. Scenario, config and benchmark changes don't change the environment version, since they're separate axes.
- **`InvoicingAgent`** wraps `run_agent` and converts each `Step` into a Probelauf `ToolCall`. `make_agent(config)` takes the YAML from `.probelauf/configs/` as a dict.

Scenarios:

| Scenario | Kind | What it checks |
|---|---|---|
| [`invoice-payment-check-001`](.probelauf/scenarios/invoice-payment-check-001.yaml) | read-only | the CONCEPT-CORE example: unpaid invoices in a date window, with an out-of-window distractor; nothing may change |
| [`invoice-mark-paid-001`](.probelauf/scenarios/invoice-mark-paid-001.yaml) | mutation | record one payment: the right invoice becomes paid at the frozen clock, a second open invoice and a similar-named customer's invoice stay open, no reminder is sent |

From this directory:

```bash
uv run probelauf validate                       # scenarios, configs and adapters load
uv run probelauf run -c baseline -k 2           # draft run over the current scenarios
uv run probelauf show baseline@draft payment-check-distractor-001
uv run probelauf release v1                     # freeze the scenarios as benchmark v1
uv run probelauf run -c baseline -b v1
uv run probelauf gate baseline@v1 candidate@v1  # exit 0 pass, 1 review, 2 block, 3 invalid
```

The e2e test drives one full `setup → reset → send → snapshot → teardown` cycle:

```bash
uv run pytest -m e2e -s        # needs the model from .env; prints the reply and tool calls
```

## Tests

```bash
uv run pytest examples/invoicing/tests
```

The server tests start `invoicing-server` on a free port and call every tool through a real MCP client.
