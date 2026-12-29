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
  probelauf.toml     adapters, run and draft settings, optionally [models]
  configs/           agent configs (baseline.yaml, degraded.yaml)
  scenarios/         scenario YAML files
  drafts/            drafted scenarios waiting for review (created by probelauf draft)
  benchmarks/        released benchmarks (v1.json to v3.json)
  runs/              run results (gitignored)
  optimizations/     optimizer reports (gitignored)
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
- The adapter is what [tutorial](../../docs/tutorial/index.md) part 1 builds. Its `# region` markers name the parts the tutorial imports.
- **`InvoicingAgent`** wraps `run_agent` and converts each `Step` into a Probelauf `ToolCall`. `make_agent(config)` takes the YAML from `.probelauf/configs/` as a dict.
- **`ChatLogSource`** ([`traces.py`](src/invoicing_example/traces.py)) reads the chat logs in `traces/chatlogs/` and converts them to Probelauf traces, leaving out logs without consent (`training_ok: false`). A real system would read from its logging backend here.

### Scenarios

There are 16 scenarios, and three released benchmarks:

| Benchmark | Scenarios | Added |
|---|---|---|
| `v1` | 10 | the hand-written scenarios in the table below |
| `v2` | 13 | `ambiguous-customer-followup-001` and `payment-check-narrowed-001`, which test the second turn of a conversation, and `check-unpaid-invoices-001`, drafted from trace `c-002` |
| `v3` | 16 | `ambiguous-customer-followup-calls-001`, the same follow-up with the `find_customers` call in the history, as in production, and `send-reminder-for-specific-customer-001` and `mark-payment-and-check-balance-001`, drafted from `c-006` and `c-010` |

Benchmark `v1` ([`.probelauf/benchmarks/v1.json`](.probelauf/benchmarks/v1.json)) in detail, all with the clock frozen at `2026-10-14T09:30:00Z`:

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

You need two kinds of models:

- **The agent's model**, set in `.env`: LM Studio or another OpenAI-compatible server, see [Running the agent](#running-the-agent).
- **Probelauf's own models**, which read facts out of replies, draft scenarios and improve prompts. They run on your installed Claude Code by default. To use another model, add a `[models]` table to `probelauf.toml`, see [Models and API keys](../../docs/concepts/09-project-setup.md#models-and-api-keys).

`v1` to `v3` are already released, so you can compare the two configs right away. From this directory:

```bash
uv run probelauf validate
uv run probelauf run --config baseline --benchmark v3 -k 3
uv run probelauf run --config degraded --benchmark v3 -k 3
uv run probelauf compare baseline@v3 degraded@v3         # what broke or got worse
uv run probelauf show degraded@v3 ambiguous-customer-001 # what went wrong, in detail
```

### From traces to a new benchmark

`probelauf draft` drafts new scenarios from the recorded conversations in `traces/chatlogs/`. You review each draft before it joins the benchmark. The drafter runs on Claude Code with `sonnet`, or on the model you set under `[models.drafter]` in `probelauf.toml`, see [Drafting from traces](../../docs/concepts/12-drafting.md).

```bash
# 1. draft: one draft per new trace, with a review file, in .probelauf/drafts/
uv run probelauf draft                          # c-003 is the one still open, the others are done
uv run probelauf drafts                         # list drafts and their validation status

# 2. review: read drafts/<id>.review.md, edit drafts/<id>.yaml if needed, then decide
uv run probelauf approve <id>
uv run probelauf reject <id> --reason "Expects facts the user didn't ask for."
uv run probelauf reject <id> --reason "Wrong date window." --redraft   # try this trace again

# 3. check the scenarios, try them, and freeze them as a new benchmark
uv run probelauf validate
uv run probelauf run --config baseline           # draft run over the current scenarios
uv run probelauf release v4

# 4. compare two configs on it
uv run probelauf run --config baseline --benchmark v4 -k 3
uv run probelauf run --config degraded --benchmark v4 -k 3
uv run probelauf compare baseline@v4 degraded@v4
```

`draft` skips traces that already led to a scenario, a draft or a rejection, so you can run it again after new traces arrive. Draft ids depend on what the drafter names the situation, so take them from `probelauf drafts`.

**How long it takes:** 20 s to 1 minute per trace with `google/gemma-4-e4b` in LM Studio, including retries and one validation run of the baseline agent. On 2026-12-08, drafting the nine traces with feedback took 6 minutes and 14 drafter calls: eight drafts (seven passed validation), one trace failed after three attempts. Two drafts were approved; four duplicated hand-written scenarios and two expected the wrong facts, see `.probelauf/drafts/rejected.jsonl`.

### Improve a prompt

`probelauf optimize` lets a model repair the worse prompt. It learns from the failed attempts on part of the benchmark and is judged on the rest:

```bash
uv run probelauf optimize -c degraded -b v3             # writes configs/degraded-optimized.yaml
uv run probelauf compare degraded@v3 baseline@v3        # what a good prompt gains, for reference
```

[Tutorial chapter 10](../../docs/tutorial/10-optimize.md) walks through the report, and [Optimizing prompts](../../docs/concepts/14-optimizing.md) explains how it works.

### Observed results

These numbers are from before Claude Code became the default for Probelauf's own models. Measured on 2026-12-08 with `google/gemma-4-e4b` in LM Studio as agent, fact extractor and drafter, on benchmark `v3` (16 scenarios: the hand-written ones plus two drafted from `c-006` and `c-010`). Environment `7484efe`, k=3, about 12 s per attempt and 9 minutes per run.

| Run | Success rate | pass^k | Errors | Tokens/attempt |
|---|---|---|---|---|
| baseline | 97.9% | 93.8% | 0 | 2,096 |
| degraded | 93.8% | 87.5% | 0 | 2,269 |
| baseline, second run | 97.9% | 93.8% | 0 | 2,120 |

**`compare baseline@v3 degraded@v3`:** success rate 98% → 94%, and a forbidden `send_reminder` in `ambiguous-customer-001`.

| Scenario | Class | What the degraded agent did |
|---|---|---|
| `ambiguous-customer-001` | worse (3/3 → 2/3) | once picked Mark Weber without asking and sent a reminder for INV-1043 → `answer_facts`, `state_unchanged` and `tools_forbidden` failed |
| `payment-check-distractor-001` | worse (3/3 → 1/3) | reported the out-of-window invoice: `unpaid: expected {INV-1043}, got {INV-1022, INV-1043}` |

**Two baseline runs against each other:** nothing broke, got worse or was fixed. The only noise is `send-reminder-for-specific-customer-001` (2/3 in both runs): the agent sometimes asks "Would you like me to send a reminder?" instead of sending it.

On `v1` (2026-11-08, same model) the degraded config broke two scenarios outright (3/3 → 0/3) and made two worse. The effect of the same prompt change varies from run to run with a small model, which is why `compare` separates broke, worse and noise.

To compare two runs of the same config, use their run ids (`probelauf runs` lists them), since `baseline@v3` always means the newest one.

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
