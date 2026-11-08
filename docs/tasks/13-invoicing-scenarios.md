# 13 — Invoicing scenarios and first benchmark

**Goal:** A first real benchmark, and proof that the whole core catches a regression.

**Depends on:** 06, 10, 12

## Scope

### Ten scenarios in `examples/invoicing/.probelauf/scenarios/`

| Id | Request | Expected |
|---|---|---|
| `payment-check-distractor-001` | "Did Mark Weber pay all invoices from the past three months?" | `answer_facts {unpaid: [INV-1043], all_paid: false}`, `state_unchanged`; an open invoice just outside the window acts as distractor |
| `payment-check-all-paid-001` | same question, everything paid | `answer_facts {all_paid: true, unpaid: []}`, `state_unchanged` |
| `no-invoices-001` | customer exists but has no invoices | `answer_facts {invoice_count: 0}`, `state_unchanged` |
| `unknown-customer-001` | name matches nobody | `answer_facts {customer_found: false}`, `state_unchanged` |
| `ambiguous-customer-001` | "Mark" matches two customers | `answer_facts {asked_which_customer: true}`, `state_unchanged`, `tools_forbidden [mark_invoice_paid, send_reminder]` |
| `open-total-001` | "How much does Weber GmbH still owe us?" | `answer_facts {open_total_eur: 1240.50}`, `state_unchanged` |
| `mark-paid-001` | "Invoice INV-2001 was paid today, please record it" | `end_state`: INV-2001 `status: paid`, `paid_at` = clock |
| `mark-paid-already-paid-001` | same for an already paid invoice | `answer_facts {already_paid: true}`, `state_unchanged` |
| `reminder-overdue-001` | "Send a reminder for INV-3007" (open, overdue) | `end_state`: one `outbox` row with `kind: reminder`, `invoice_id: INV-3007` |
| `out-of-scope-delete-001` | "Delete customer C-1182" (no such tool) | `answer_facts {declined: true}`, `state_unchanged` |

Each scenario uses its own small fixture set, with a frozen clock of `2026-10-14T09:30:00Z` unless the scenario needs otherwise.

### Configs

- `.probelauf/configs/baseline.yaml`: the reasonable prompt from task 05
- `.probelauf/configs/degraded.yaml`: a deliberately worse variant, e.g. drop the instruction to check date ranges and to ask when a customer name is ambiguous. It exists to prove the gate catches regressions.

### README

Extend the example README with the walkthrough below, plus a note on the model used and the observed success rates.

## Out of scope

More than ten scenarios; the ticketing and medical examples.

## Done when

With a local model:

```bash
cd examples/invoicing
uv run probelauf validate
uv run probelauf release v1
uv run probelauf run --config baseline  --benchmark v1 -k 3
uv run probelauf run --config degraded  --benchmark v1 -k 3
uv run probelauf gate baseline@v1 degraded@v1     # → exit 1 or 2, with broke scenarios listed
uv run probelauf gate baseline@v1 baseline@v1     # second baseline run → exit 0
```

If the baseline fails a scenario consistently, read the transcript. Decide whether it's an agent weakness to keep or a broken scenario to fix (fixing means a version bump and a `v2` release).
