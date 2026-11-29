# Quickstart

The fastest way to understand Probelauf is to watch it catch a regression. The repository ships a complete system under test, the [invoicing example](../../examples/invoicing/README.md), with two agent configs: a reasonable `baseline` and a deliberately worse `degraded`. In about fifteen minutes you run both and see the comparison catch the bad one.

## What you need

- [uv](https://docs.astral.sh/uv/) and Python 3.13 or newer.
- An OpenAI-compatible model server with a model that can call tools. Locally, [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b` works. A hosted API works too.

## 1. Install

```bash
git clone <repository url> probelauf
cd probelauf
uv sync                 # installs the core, the examples and the dev tools
uv run pytest           # optional: all offline tests, no model needed
```

## 2. Point it at your model

```bash
cp .env.example .env
```

`.env` holds three endpoints. All may point to the same server:

| Variables | Used for |
|---|---|
| `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `AGENT_MODEL` | the example agent, the thing being tested |
| `PROBELAUF_EXTRACTOR_*` | the fact extractor, which reads facts out of the agent's replies (see [Checks](05-checks.md#answer-facts)) |
| `PROBELAUF_DRAFTER_*` | the drafter, only for `probelauf draft` (see [Drafting](12-drafting.md)) |

Every variable is listed in [Project setup](09-project-setup.md#environment-variables-and-env).

The defaults point to LM Studio on `http://127.0.0.1:1234/v1`.

## 3. Look around

```bash
cd examples/invoicing
uv run probelauf validate
```

Every command finds the project by looking for `.probelauf/` upwards from the current directory, like git. What's in there:

```
.probelauf/
├── probelauf.toml          which adapters connect Probelauf to the example
├── scenarios/              the test cases, one YAML file each
├── configs/                baseline.yaml and degraded.yaml, the two agent variants
└── benchmarks/v1.json      a released, frozen set of ten scenarios
```

Open `scenarios/payment-check-distractor-001.yaml`. It asks whether Mark Weber paid his invoices from the past three months. One open invoice sits just *outside* that window: an agent that ignores the date range reports it and fails.

## 4. Run the baseline

```bash
uv run probelauf run -c baseline -b v1 -k 3
```

Probelauf starts the example's MCP server once, then runs each of the ten scenarios three times. Before every attempt it resets the database to the scenario's fixtures and freezes the clock. You get one line per attempt and a summary at the end:

```
run 20261108-161258-baseline-9b15: 10 scenario(s) × 3, config baseline
ambiguous-customer-001        #1  pass          9.4s
...
payment-check-distractor-001  #3  pass          11.2s
...

20261108-161258-baseline-9b15: success rate 100%, pass^k 100%, 0 error(s)
```

Thirty attempts take a few minutes with a small local model.

## 5. Run the change and compare

```bash
uv run probelauf run -c degraded -b v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1
```

`baseline@v1` means "the newest complete run of config `baseline` on benchmark `v1`". `compare` puts the two runs side by side, scenario by scenario. A typical result:

- `payment-check-distractor-001` **broke**: it passed 3/3 before and 0/3 now, because the degraded prompt reports the out-of-window invoice.
- `ambiguous-customer-001` **broke**: the degraded agent picks one of two "Mark"s without asking, and sends him a reminder.
- At the top, the success rate drops, and the report lists every **forbidden call**: the degraded agent sent `send_reminder`, which the scenario forbids.
- One or two scenarios are **noise**: they pass sometimes. If one dropped, e.g. from 3/3 to 1/3, it's listed as **worse**, a partial regression.

Your numbers may differ with another model. What matters is that the report shows what got worse and why.

## 6. See what went wrong

```bash
uv run probelauf show degraded@v1 ambiguous-customer-001 --failed
```

This prints the failed attempts: each check with its reason, every tool call with its arguments and result, the reply, the facts the extractor read from it, and the diff of the database.

## What just happened

You tested a **prompt change** without trusting anyone's opinion of the answers:

1. **Scenarios** fixed the world (fixtures, clock) and said what must be true afterwards.
2. A **run** repeated every scenario k times, because the agent is nondeterministic.
3. **Checks** graded each attempt from the reply's facts, the database and the tool calls.
4. **Compare** sorted each scenario into *broke*, *fixed* or *noise*, listed what got worse, and showed the forbidden calls.

## Next steps

- Learn every step yourself: the [tutorial](../tutorial/index.md) builds the adapter, writes and drafts scenarios, releases a benchmark and checks a change.
- Understand the parts: [Overview](01-overview.md), then the concept pages from [Scenario](02-scenario.md) on.
- Test your own agent: run `uv run probelauf init` in its repository, then follow [Integrating your own system](11-integrating.md).
- Look up a term: [Glossary](glossary.md).
