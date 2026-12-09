# 5. Scenarios from traces

::: info Measured output
The output on this page is from a real run on 2026-12-09 with `google/gemma-4-e4b` in LM Studio as agent, extractor and drafter. Draft ids and contents depend on the drafter: yours will differ, and that's the point of the review.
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

- **`traces`** names a function that returns the recorded conversations. The example ships one that reads its JSON chat logs; for your own system you'd read your logging backend, or export to Probelauf's own trace format and set `traces_dir` instead, see [Drafting from traces](../concepts/12-drafting.md#the-built-in-format).
- **`policy_config`** names the config whose prompt defines correct behaviour. The drafter reads its rules ("ask when a name matches several customers"), never the config under test. Otherwise a worse prompt would draft scenarios that expect the worse behaviour.

Set the drafter endpoint in `.env` (`PROBELAUF_DRAFTER_MODEL`, `_BASE_URL`, `_API_KEY`). Drafting is harder than extracting facts, so use the strongest model you have.

```bash
uv run probelauf validate --env
```

```
✓ ok  2 scenario(s), 1 config(s), 0 benchmark(s)
```

With `--env`, `validate` starts the system and checks that `describe()` and `call_tool()` work.

## Draft

Start with three traces; each takes a minute or so with a small local model. `c-002` is the wrong thumbs-up from above, `c-004` a correctly recorded payment, `c-005` a reminder for "Mark" when two customers match:

```bash
uv run probelauf draft --only 'c-00[245]'
```

```
drafting 3 trace(s), up to 3 attempt(s) each
▸ c-002  turn 1, positive feedback
  ⚠ attempt 1 rejected: an agent that does nothing passes; add answer_facts (e.g. declined: true),
    or an end_state the agent has to bring about
  validating against baseline
  ✓ check-unpaid-invoices-001  2 attempt(s), validation ✓ pass  1m 21s
▸ c-004  turn 1, positive feedback
  ⚠ attempt 1 rejected: reference call 0 mark_invoice_paid({"invoice_id": "INV-1043"}) failed on the
    fixtures: Error executing tool mark_invoic…
  ⚠ attempt 2 rejected: fixtures can't be seeded: IntegrityError: FOREIGN KEY constraint failed
  validating against baseline
  ✓ mark-specific-invoice-as-paid-001  3 attempt(s), validation ✓ pass  44s
▸ c-005  turn 1, negative feedback
  validating against baseline
  ✓ ask-customer-clarification-001  1 attempt(s), validation ✓ pass  27s
╭─ draft ────────────────────────────────────────────────────────────────────╮
│ traces read     11                                                         │
│ not selected    8 (8 not matching --only c-00[245])                        │
│ skipped         0 already processed, 0 without feedback, 0 without consent │
│ drafts written  3 (3 pass validation)                                      │
│ failed          0                                                          │
│ drafter calls   6                                                          │
╰────────────────────────────────────────────────────────────────────────────╯
next: probelauf drafts, then approve or reject each draft
```

For each trace, Probelauf picks the turn to test (the first one with negative feedback, or the last positive one), builds the scenario's skeleton from the trace without any model, asks the drafter for the parts that need judgment, runs the reference calls, and finally runs the draft once against your baseline agent. If anything doesn't fit together, the draft goes back to the drafter with the error. That's what happened to the first attempt for `c-002`: it expected nothing an agent would have to do, so an agent that does nothing would have passed it.

`c-004` shows the other way a draft is made, and the retries. A positively rated turn that changed data is first tried without the drafter: its recorded calls are the reference solution. That fails here, because the trace only holds the write, `mark_invoice_paid`, and its result is the invoice *after* the payment. The open invoice before it isn't in the trace, so the call finds nothing. The drafter takes over, forgets the customer the invoice belongs to (the foreign key error), and gets it right on the third attempt.

```bash
uv run probelauf drafts
```

lists what's waiting for you, with the kind of situation (`read_only`, `mutation`, `ambiguity`, ...) and whether the baseline agent passed it:

```
draft                                archetype    validation    from
ask-customer-clarification-001       ambiguity    ✓ pass        c-005
check-unpaid-invoices-001            read_only    ✓ pass        c-002
mark-specific-invoice-as-paid-001    read_only    ✓ pass        c-004

evidence: one review file per draft, e.g. .probelauf/drafts/ask-customer-clarification-001.review.md
next: probelauf approve ID, or probelauf reject ID --reason "…"
```

The kind is the drafter's guess, and not always right: marking an invoice paid is a mutation.

## Review

This is the step Probelauf can't do for you. Open `.probelauf/drafts/<id>.review.md` next to `<id>.yaml`. It shows:

- the drafter's reasoning, and the trace with the tested turn marked,
- which fixtures came from the trace, and which the drafter **added**: check those first,
- every reference call with what it actually returned,
- the expected outcome, with facts marked **confirm by hand** where code couldn't check them,
- the validation run against your baseline agent.

Ask three questions. Does the scenario test what the user actually wanted? Would a correct agent pass it? Would the agent from the trace fail it?

For the drafts from `c-004` and `c-005`, all three answers are yes. The draft from `c-002` fails the last question. Its fixtures, expected outcome and reference calls:

```yaml
fixtures:
  customers:
  - {id: C-1502, name: Lena Vogel, email: lena.vogel@example.com}
expected:
  answer_facts:
    unpaid: []
  state_unchanged: true
origin:
  reference_calls:
  - name: find_customers
    args: {name: Lena Vogel}
  - name: get_invoices
    args: {customer_id: C-1502, date_from: '2026-09-01', status: open}
```

It expects exactly the answer the trace's agent gave, the one that was wrong. The review file says why. The drafter's reasoning: *"Although the user did not specify a date range, the successful trace included a filter starting from 2026-09-01, so this must be replicated."* It took the thumbs-up for the truth, copied the date filter nobody asked for, and so never added the open invoice that the filter hid. Every automatic check passed: the facts match what the reference calls return, and the baseline agent passed the validation run. Only a person who reads the trace sees that the scenario certifies the mistake.

Fix it by hand in its YAML. Add the hidden invoice, and a paid one so that "all paid" isn't the right answer by accident, expect the open one, and drop `date_from` from the reference call, so that the record of how the expectation came about is right too:

```yaml
fixtures:
  customers:
  - {id: C-1502, name: Lena Vogel, email: lena.vogel@example.com}
  invoices:
  - {id: INV-1070, customer_id: C-1502, date: '2026-08-12', due_date: '2026-09-11', amount_cents: 32000, currency: EUR, status: open, paid_at: null}
  - {id: INV-1088, customer_id: C-1502, date: '2026-09-15', due_date: '2026-10-15', amount_cents: 21000, currency: EUR, status: paid, paid_at: '2026-09-30T10:00:00Z'}
expected:
  answer_facts:
    unpaid: [INV-1070]
  state_unchanged: true
origin:
  reference_calls:
  - name: find_customers
    args: {name: Lena Vogel}
  - name: get_invoices
    args: {customer_id: C-1502, status: open}
```

Then decide, with the ids `probelauf drafts` showed you:

```bash
uv run probelauf approve check-unpaid-invoices-001
uv run probelauf reject <id> --reason "Expects facts the user didn't ask for."
```

`approve` validates the draft and moves it to `scenarios/`. `reject` deletes it and records the reason; the drafter sees it the next time. Add `--redraft` to try the same trace again. A draft that's almost right is often faster to fix by hand in its YAML before you approve it.

Approve all three, the one from `c-002` after your fix. The next chapters assume they are in your benchmark, five scenarios with the two from chapter 3. If one of your drafts can't be saved by an edit, reject it with a reason; you've then seen both. `draft` skips traces it has already handled, so you can run it again when new conversations arrive.

::: tip Why a person decides
A drafter that writes its own tests and grades against them can be confidently wrong in both places. Audits of agent benchmarks keep finding tasks whose checks reward the wrong behaviour; one found that τ-bench counted empty responses as successful [[ABC]](#sources). Your review is what keeps a mistake in a draft from becoming the standard your agent is measured against.
:::

## Sources

- **[ABC]** Zhu et al. *Establishing Best Practices for Building Rigorous Agentic Benchmarks.* 2025. [arXiv:2507.02825](https://arxiv.org/abs/2507.02825)

All sources: [References](../references.md).

**Next:** [freeze the scenarios as a benchmark](06-release.md).
