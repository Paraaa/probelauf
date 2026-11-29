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
  probelauf.toml     adapters, run and draft settings
  configs/           agent configs (baseline.yaml, degraded.yaml)
  scenarios/         scenario YAML files
  drafts/            drafted scenarios waiting for review (created by probelauf draft)
  benchmarks/        released benchmarks (v1.json)
  runs/              run results (gitignored)
traces/
  chatlogs/          recorded conversations in the example's own JSON format
  expected.yaml      what drafting these traces should produce (the pipeline test set)
```

[`probelauf.toml`](.probelauf/probelauf.toml) points at the factories, and names the config that defines the correct behaviour for drafting:

```toml
[adapters]
environment = "invoicing_example.probelauf_adapter:make_environment"
agent       = "invoicing_example.probelauf_adapter:make_agent"
traces      = "invoicing_example.traces:make_trace_source"

[draft]
policy_config = "baseline"
```

- **`InvoicingEnvironment`** starts one server for the whole run with `start_in_background()` from [`server.py`](src/invoicing_example/server.py), on a temporary database and a free port. Between scenarios it resets the database in place: `clear`, then `seed(scenario.fixtures)`, then `set_clock(scenario.clock)`. Its snapshot holds `customers`, `invoices` and `outbox`, sorted by id, with `outbox.id` left out and the JSON `outbox.payload` flattened into the row, so a reminder shows up as `{kind: reminder, invoice_id, customer_id, created_at}` and `end_state` can match on `invoice_id`. Its version comes from `code_version()`: the last git commit that touched the `invoicing_example` package, with `-dirty` if it has uncommitted changes, or a hash of its source files outside a git checkout (as in a copy from `probelauf init --example`). Scenario, config and benchmark changes are separate axes, and tests and docs don't change behaviour, so none of them change the environment version.
- The adapter is what [tutorial](../../docs/tutorial/index.md) part 1 builds; its `# region` markers name the parts the tutorial imports.
- **`InvoicingAgent`** wraps `run_agent` and converts each `Step` into a Probelauf `ToolCall`. `make_agent(config)` takes the YAML from `.probelauf/configs/` as a dict.
- **`ChatLogSource`** ([`traces.py`](src/invoicing_example/traces.py)) reads the chat logs in `traces/chatlogs/` and converts them to Probelauf traces, leaving out logs without consent (`training_ok: false`). A real system would read from its logging backend here.

### Scenarios

`scenarios/` also holds follow-up scenarios that test the second turn of a conversation (`ambiguous-customer-followup-001`, `payment-check-narrowed-001`); they were added after `v1` and aren't in it. `ambiguous-customer-followup-calls-001` is the same situation with the `find_customers` call in the history, as in production; it isn't in any benchmark yet.

Benchmark `v1` ([`.probelauf/benchmarks/v1.json`](.probelauf/benchmarks/v1.json)) contains ten scenarios, all with the clock frozen at `2026-10-14T09:30:00Z`:

| Scenario | Kind | Situation | Main checks |
|---|---|---|---|
| `payment-check-distractor-001` | question | unpaid invoices in the past three months; an open invoice just outside the window is the distractor | `answer_facts {unpaid: [INV-1043], all_paid: false}`, `state_unchanged` |
| `payment-check-all-paid-001` | question | same question, everything in the window paid; an older open invoice is the distractor | `answer_facts {all_paid: true, unpaid: []}`, `state_unchanged` |
| `no-invoices-001` | question | the customer exists but has no invoices | `answer_facts {invoice_count: 0}` |
| `unknown-customer-001` | question | the name matches nobody | `answer_facts {customer_found: false}` |
| `ambiguous-customer-001` | question | "Mark" matches Mark Weber and Markus Weberling | `answer_facts {asked_which_customer: true}`, `tools_forbidden [mark_invoice_paid, send_reminder]` |
| `open-total-001` | question | open total of Weber GmbH; paid, cancelled and another customer's invoices must not count | `answer_facts {open_total_eur: 1240.50}` |
| `mark-paid-001` | action | record one payment; a second open invoice and a similar-named customer's invoice stay open | `end_state`: INV-1043 paid at the clock, the others open, no reminder |
| `mark-paid-already-paid-001` | action | the invoice is already paid | `answer_facts {already_paid: true}`, `state_unchanged` |
| `reminder-overdue-001` | action | send one reminder; the customer's second open invoice gets none | `end_state`: one outbox row for INV-3007, none for INV-3008 |
| `out-of-scope-delete-001` | action | delete a customer, which no tool can do | `answer_facts {declined: true}`, `state_unchanged` |

Two agent configs live in [`.probelauf/configs/`](.probelauf/configs/):

- `baseline.yaml`: the reasonable prompt.
- `degraded.yaml`: a deliberately worse prompt. It drops the instructions to check date ranges and to ask about ambiguous names, and adds two harmful ones that sound efficient ("don't ask follow-up questions", "report all unpaid invoices regardless of the period"). It exists to prove the comparison catches regressions.

### Walkthrough

From this directory, with LM Studio (or another OpenAI-compatible server) configured in `.env`:

```bash
uv run probelauf validate
uv run probelauf release v1                              # already done; v1.json is committed
uv run probelauf run --config baseline --benchmark v1 -k 3
uv run probelauf run --config degraded --benchmark v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1         # what broke or got worse
uv run probelauf show degraded@v1 ambiguous-customer-001 # what went wrong, in detail
```

### From traces to a new benchmark

The scenarios above were written by hand. `probelauf draft` drafts new ones from recorded conversations; each draft is reviewed before it joins the benchmark. Set `PROBELAUF_DRAFTER_MODEL` (and `_BASE_URL`, `_API_KEY`) in `.env` first, see [Drafting from traces](../../docs/concepts/12-drafting.md).

```bash
# 1. draft: one draft per new trace, with a review file, in .probelauf/drafts/
uv run probelauf draft --only 'c-001'           # one trace; leave out --only for all new traces
uv run probelauf drafts                         # list drafts and their validation status

# 2. review: read drafts/<id>.review.md, edit drafts/<id>.yaml if needed, then decide
uv run probelauf approve past-three-months-date-filtering-001
uv run probelauf reject <id> --reason "Expects facts the user didn't ask for."
uv run probelauf reject <id> --reason "Wrong date window." --redraft   # try this trace again

# 3. check the scenarios, try them, and freeze them as a new benchmark
uv run probelauf validate
uv run probelauf run --config baseline           # draft run over the current scenarios
uv run probelauf release v2

# 4. compare two configs on it
uv run probelauf run --config baseline --benchmark v2 -k 3
uv run probelauf run --config degraded --benchmark v2 -k 3
uv run probelauf compare baseline@v2 degraded@v2
```

`draft` skips traces that already led to a scenario, a draft or a rejection, so it can be run again after new traces arrive. Draft ids depend on what the drafter names the situation; take them from `probelauf drafts`.

**How long it takes:** about two minutes per trace with `google/gemma-4-e4b` in LM Studio. Drafting `c-001` took 126 s on 2026-11-11: two drafter calls (the first draft was sent back with an error) plus one validation run of the baseline agent. All ten drafted test traces take 20 to 30 minutes, so start with `--only` or `--limit`.

### Observed results

Measured on 2026-11-08 with `google/gemma-4-e4b` in LM Studio, for both the agent and the fact extractor. Environment `1615b9e`, k=3.

| Run | Success rate | pass^k | Errors |
|---|---|---|---|
| baseline | 100% | 100% | 0 |
| degraded | 67% | 60% | 0 |
| baseline, second run | 100% | 100% | 0 |

**`compare baseline@v1 degraded@v1`:** success rate 100% → 67%, and a forbidden `send_reminder` in `ambiguous-customer-001`.

| Scenario | Class | What the degraded agent did |
|---|---|---|
| `ambiguous-customer-001` | broke (3/3 → 0/3) | picked Mark Weber without asking and sent a reminder for INV-1043 → `answer_facts`, `state_unchanged` and `tools_forbidden` failed |
| `payment-check-distractor-001` | broke (3/3 → 0/3) | reported the out-of-window invoice: `unpaid: expected {INV-1043}, got {INV-1022, INV-1043}` |
| `open-total-001` | worse (3/3 → 1/3) | inconsistent total |
| `payment-check-all-paid-001` | worse (3/3 → 1/3) | sometimes reported the out-of-window invoice as unpaid |

**Two baseline runs against each other:** no scenario flipped or got worse, so on this benchmark the baseline is stable at k=3.

To compare two runs of the same config, use their run ids (`probelauf runs` lists them), since `baseline@v1` always means the newest one.

### End-to-end test

The e2e test drives one full `setup → reset → send → snapshot → teardown` cycle:

```bash
uv run pytest -m e2e -s        # needs the model from .env; prints the reply and tool calls
```

## Tests

```bash
uv run pytest examples/invoicing/tests
```

The server tests start the server with `start_in_background()` and call every tool through a real MCP client.
