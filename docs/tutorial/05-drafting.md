# 5. Scenarios from traces

::: warning Draft
Draft ids and the drafter's output depend on the model; the ids below are placeholders until step 7 has run.
:::

You wrote two scenarios and thought of the traps yourself. That works, but you only write the cases you think of. Your agent's real conversations show what users actually ask, and where the agent actually went wrong. `probelauf draft` turns recorded conversations, **traces**, into draft scenarios. You review every one before it counts.

## The idea: a trace is a template, not the truth

Open `traces/chatlogs/c-002.json`. A staff member asked *"Does Lena Vogel have any unpaid invoices?"*, the agent said *"No, Lena Vogel has paid all her invoices"*, and the staff member gave it a thumbs up. Look at the tool calls: the agent filtered by a date nobody asked for, and an older open invoice, INV-1070, never showed up. The answer was wrong, and the feedback said it was right.

That's why Probelauf never takes the expected outcome from the trace. The trace supplies the situation: the clock, the conversation, and the records the agent saw. A drafter model then proposes what a *correct* agent would do (the **reference calls**), and Probelauf runs those calls against the seeded system. What they return and change is the expected outcome: **ground truth by execution**, not by anyone's opinion. [Drafting from traces](../concepts/12-drafting.md) has the full pipeline.

## Step 4 of the adapter: let Probelauf call tools

To run reference calls, Probelauf needs two more methods on your environment: `describe()` lists the tools and the tables fixtures can fill, `call_tool()` calls one tool. Add them to `InvoicingEnvironment`, after `mcp_servers()`:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#drafting

The drafter also gets free-text notes on what the tool list doesn't say. Put them near the top of the file, after the imports:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#description-notes

And two helpers at the end, which turn an MCP tool result into plain JSON:

<<< @/../examples/invoicing/src/invoicing_example/probelauf_adapter.py#tool-results

The `read_only` flag matters: Probelauf uses it to forbid every writing tool the reference solution doesn't need. The notes tell the drafter what the schema doesn't, like amounts being in cents.

## Configure drafting

Replace `.probelauf/probelauf.toml` with its final version:

<<< @/../examples/invoicing/.probelauf/probelauf.toml

- **`traces`** names a function that returns the recorded conversations. The example ships one that reads its JSON chat logs; for your own system you'd read your logging backend, or export to Probelauf's own trace format.
- **`policy_config`** names the config whose prompt defines correct behaviour. The drafter reads its rules ("ask when a name matches several customers"), never the config under test. Otherwise a worse prompt would draft scenarios that expect the worse behaviour.

Set the drafter endpoint in `.env` (`PROBELAUF_DRAFTER_MODEL`, `_BASE_URL`, `_API_KEY`). Drafting is harder than extracting facts, so use the strongest model you have.

```bash
uv run probelauf validate --env
```

With `--env`, `validate` starts the system and checks that `describe()` and `call_tool()` work.

## Draft

Start with three traces; each takes a minute or two with a small local model. `c-002` is the wrong thumbs-up from above, `c-004` a correctly recorded payment (its recorded calls are the reference solution, so it needs no drafter model at all), `c-005` a reminder for "Mark" when two customers match:

```bash
uv run probelauf draft --only 'c-00[245]'
```

```
drafting 3 trace(s), up to 3 attempt(s) each
[1/3] c-002  drafting (turn 1, positive feedback)
[1/3] c-002  validating against baseline
[1/3] c-002  → unpaid-invoices-no-date-filter-001.yaml  (1 attempt(s), validation pass), 1m 48s, about 3m 36s left
[2/3] c-004  drafting (turn 1, positive feedback)
...
```

For each trace, Probelauf picks the turn to test (the first one with negative feedback, or the last positive one), builds the scenario's skeleton from the trace without any model, asks the drafter for the parts that need judgment, runs the reference calls, and finally runs the draft once against your baseline agent. If anything doesn't fit together, the draft goes back to the drafter with the error.

```bash
uv run probelauf drafts
```

lists what's waiting for you, with the kind of situation (`read_only`, `mutation`, `ambiguity`, ...) and whether the baseline agent passed it.

## Review

This is the step Probelauf can't do for you. Open `.probelauf/drafts/<id>.review.md` next to `<id>.yaml`. It shows:

- the drafter's reasoning, and the trace with the tested turn marked,
- which fixtures came from the trace, and which the drafter **added**: check those first,
- every reference call with what it actually returned,
- the expected outcome, with facts marked **confirm by hand** where code couldn't check them,
- the validation run against your baseline agent.

Ask three questions. Does the scenario test what the user actually wanted? Would a correct agent pass it? Would the agent from the trace fail it? For the draft from `c-002`, the answer to the last one should be yes: it expects INV-1070 among the unpaid invoices.

Then decide:

```bash
uv run probelauf approve unpaid-invoices-no-date-filter-001
uv run probelauf reject <id> --reason "Expects facts the user didn't ask for."
```

`approve` validates the draft and moves it to `scenarios/`. `reject` deletes it and records the reason; the drafter sees it the next time. Add `--redraft` to try the same trace again. A draft that's almost right is often faster to fix by hand in its YAML before you approve it.

Approve the drafts from `c-002` and `c-005` (after reading them!), and fix or reject the third, so you've seen both. The next chapters assume the ambiguity scenario from `c-005` is in your benchmark. `draft` skips traces it has already handled, so you can run it again when new conversations arrive.

::: tip Why a person decides
A drafter that writes its own tests and grades against them can be confidently wrong in both places. Audits of agent benchmarks keep finding tasks whose checks reward the wrong behaviour; one found that τ-bench counted empty responses as successful [[ABC]](#sources). Your review is what keeps a mistake in a draft from becoming the standard your agent is measured against.
:::

## Sources

- **[ABC]** Zhu et al. *Establishing Best Practices for Building Rigorous Agentic Benchmarks.* 2025. [arXiv:2507.02825](https://arxiv.org/abs/2507.02825)

All sources: [References](../references.md).

**Next:** [freeze the scenarios as a benchmark](06-release.md).
