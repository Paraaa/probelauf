# 1. Setup

## Install

Create a folder for the tutorial and install Probelauf with the examples' dependencies:

```bash
mkdir invoicing-tutorial && cd invoicing-tutorial
uv init --bare                       # or: python -m venv .venv && source .venv/bin/activate
uv add 'probelauf[examples] @ git+https://github.com/Paraaa/probelauf'
# or: pip install 'probelauf[examples] @ git+https://github.com/Paraaa/probelauf'
```

Probelauf isn't on PyPI yet, so this installs it from GitHub. Once it is, `uv add 'probelauf[examples]'` will do.

The `examples` extra adds what the example systems need beyond Probelauf itself: the MCP SDK. Probelauf alone doesn't depend on MCP.

## Get the example

```bash
uv run probelauf init --example invoicing
```

This copies the invoicing system into the current folder, next to an empty Probelauf project:

```
invoicing-tutorial/
├── invoicing_example/      the system under test: MCP server, database, agent
│   ├── server.py
│   ├── db.py
│   ├── agent.py
│   ├── paths.py            finds traces/ and .probelauf/ next to the package
│   └── traces.py           reads the recorded conversations (chapter 5)
├── traces/chatlogs/        recorded conversations, one JSON file each
├── .env.example
└── .probelauf/             empty apart from a .gitignore: this is where your work goes
```

None of this code knows about Probelauf. That's the situation you're in with your own system, too.

## Look at the system

The system manages customers and invoices. It has three tables, `customers`, `invoices` and `outbox`, and six tools:

| Tool | What it does |
|---|---|
| `get_current_date()` | today's date |
| `find_customers(name)` | customers whose name contains `name` |
| `get_customer(customer_id)` | one customer |
| `get_invoices(customer_id, date_from?, date_to?, status?)` | a customer's invoices, filtered |
| `mark_invoice_paid(invoice_id)` | records a payment |
| `send_reminder(invoice_id)` | queues a payment reminder |

Two details make it testable, and your own system will need them too:

- **A clock you can set.** The server never reads the real time. It reads it from a table, so "the past three months" means the same thing in every test.
- **An outbox.** `send_reminder` doesn't send anything. It writes a row to `outbox`, so a test can see what the agent *would have* sent.

The [invoicing README](../../examples/invoicing/README.md#clock-and-outbox-the-pattern-your-real-system-needs) explains both patterns.

The agent in `agent.py` is a plain tool loop over the OpenAI Chat Completions API. Its system prompt comes from a config file, which you write in the next chapter. The model comes from `AGENT_MODEL` in `.env`, unless the config sets `model:`.

## Point it at your model

```bash
cp .env.example .env
```

`.env` says which model does what:

| Variables | Used for | Default |
|---|---|---|
| `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `AGENT_MODEL` | the agent, the thing being tested | LM Studio on `http://127.0.0.1:1234/v1` with `google/gemma-4-e4b` |
| `PROBELAUF_EXTRACTOR_*` | the fact extractor, which reads facts out of the agent's replies (chapter 3) | Claude Code, `haiku` |
| `PROBELAUF_DRAFTER_*` | the drafter, which turns conversations into scenarios (chapter 5) | Claude Code, `sonnet` |
| `PROBELAUF_OPTIMIZER_*` | the optimizer, which rewrites the agent's prompt (chapter 10) | Claude Code, `sonnet` |

The agent needs a server that speaks the OpenAI Chat Completions API. Probelauf's own three models run on your installed Claude Code (`BACKEND=claude-code`): Probelauf starts `claude -p` without tools in an empty folder, so Claude sees only what each step sends it. If you'd rather not use Claude Code, set `BACKEND=openai` and an endpoint for each, as described in [Project setup](../concepts/09-project-setup.md#environment-variables-and-env), where every variable is listed.

**Next:** [connect the system to Probelauf](02-connect.md).
