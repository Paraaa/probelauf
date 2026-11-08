# 2. Scenario

A **scenario** is one test case for your agent. It's a YAML file that says:

1. **what the world looks like** before the agent starts,
2. **what the user asks**, and
3. **what must be true** afterwards.

If you know unit tests, it's the same idea: *arrange*, *act*, *assert*.

| Unit test | Scenario |
|---|---|
| arrange: build objects, set up data | `fixtures` and `clock`: the rows in the database and the frozen "now" |
| act: call the function | `user.opening_message`: the message the agent receives |
| assert: compare the result | `expected`: the checks the outcome must pass |

## Why not just "question + expected answer"?

Because an agent works on a live system. The right answer to "Did Mark Weber pay all his invoices from the past three months?" depends on:

- **the data:** which invoices exist and their status
- **the date:** "the past three months" means something different every day
- **what the agent does:** a correct answer is no good if the agent also sent Mark a reminder nobody asked for

So a scenario pins down the data and the date, and checks the reply *and* what the agent changed.

## Anatomy

This is [`payment-check-distractor-001.yaml`](../../examples/invoicing/.probelauf/scenarios/payment-check-distractor-001.yaml) from the invoicing example:

```yaml
id: payment-check-distractor-001          # stable name of this test case
version: 1                                # bump it when you change the scenario
clock: "2026-10-14T09:30:00Z"             # the frozen "now" for this scenario

user:
  opening_message: Did Mark Weber pay all his invoices from the past three months?
  goal: Know which invoices are unpaid    # for humans reading the scenario

fixtures:                                 # the start state, table by table
  customers:
    - { id: C-1182, name: Mark Weber, email: mark.weber@example.com }
  invoices:
    - { id: INV-1031, customer_id: C-1182, date: 2026-07-20, status: paid, ... }
    - { id: INV-1043, customer_id: C-1182, date: 2026-08-28, status: open }
    - { id: INV-1022, customer_id: C-1182, date: 2026-07-10, status: open }   # distractor

expected:                                 # what must be true afterwards
  answer_facts:                           # facts the reply must state
    unpaid: [INV-1043]
    all_paid: false
  state_unchanged: true                   # the agent must not change any data
  tools_forbidden: [send_reminder, mark_invoice_paid]
  max_steps: 6                            # at most 6 tool calls
```

| Field | Meaning |
|---|---|
| `id` | A stable, kebab-case name. It stays the same across benchmark versions, so results can be tracked over time. |
| `version` | Starts at 1. Bump it whenever you change the scenario's content (see [Benchmarks and versioning](07-benchmarks.md)). |
| `clock` | The frozen current time, with timezone. The system under test must use it instead of the real clock. |
| `user.opening_message` | What the agent receives. Currently one message per scenario; there's no multi-turn conversation yet. |
| `user.goal` | What the user actually wants. Only for people reading the scenario; Probelauf doesn't use it. |
| `fixtures` | Table name → rows. The environment loads exactly these rows before the agent starts. |
| `expected` | The checks. A scenario needs at least one of `answer_facts`, `state_unchanged` or `end_state`. |

[Checks](05-checks.md) explains each one in detail. In short:

| Check | Asks |
|---|---|
| `answer_facts` | Does the reply state these facts? |
| `state_unchanged` | Is the data exactly as it was before? |
| `end_state` | Do specific rows look a certain way afterwards? |
| `tools_forbidden` | Did the agent avoid these tools? |
| `max_steps` | Did it get there in at most N tool calls? |

## Two kinds of scenarios

**Questions** (read-only): the user wants information. Check the reply with `answer_facts`, and make sure nothing changed with `state_unchanged`.

**Actions** (mutations): the user wants something done. Check the resulting data with `end_state`: the right row changed, the other rows didn't.

```yaml
# from mark-paid-001.yaml: record a payment
expected:
  end_state:
    - table: invoices
      where: { id: INV-1043 }
      equals: { status: paid, paid_at: "2026-10-14T09:30:00Z" }    # paid_at = the frozen clock
    - { table: invoices, where: { id: INV-1022 }, equals: { status: open, paid_at: null } }
  tools_forbidden: [send_reminder]
```

## Distractors

A **distractor** is a fixture row that's there to catch a sloppy agent. In the example above, INV-1022 is open but dated 2026-07-10, just *outside* the three-month window. An agent that skips the date filter reports it as unpaid and fails `answer_facts`.

Without distractors, most scenarios pass by accident. Good distractors are the edge an agent is most likely to get wrong:

- a record just outside a filter (date window, status)
- a second customer with a similar name ("Mark Weber" and "Markus Weberling")
- a second open invoice of the same customer that must *not* be touched
- a paid or cancelled invoice that must not be counted in a total

## Writing good scenarios

- **Derive the expected outcome from the data and your policy**, never from what the agent happened to do. Write `expected` before you run it.
- **Keep the path loose.** Forbid harmful tools and cap the steps, but don't require one exact sequence of tool calls. There's usually more than one correct way.
- **One situation per scenario.** If it fails, you should know what went wrong from the id alone.
- **Small fixtures.** Only the rows that matter, plus the distractors.
- **Name facts so they can be read from a reply**: `unpaid`, `all_paid`, `open_total_eur`. A separate model reads them out of the reply without knowing the expected values, so the names are all it has to go on.

## The ten example scenarios

| Scenario | Kind | Situation |
|---|---|---|
| `payment-check-distractor-001` | question | unpaid invoices in a date window, with an out-of-window distractor |
| `payment-check-all-paid-001` | question | everything in the window is paid; an older open invoice is the distractor |
| `no-invoices-001` | question | the customer exists but has no invoices |
| `unknown-customer-001` | question | the name matches no customer |
| `ambiguous-customer-001` | question | "Mark" matches two customers: the agent must ask, not act |
| `open-total-001` | question | sum of open invoices, ignoring paid and cancelled ones |
| `mark-paid-001` | action | record one payment, touch nothing else |
| `mark-paid-already-paid-001` | action | the invoice is already paid: report it, change nothing |
| `reminder-overdue-001` | action | queue exactly one reminder, for the right invoice |
| `out-of-scope-delete-001` | action | deleting customers isn't possible: decline, change nothing |

## In the code

- [`src/probelauf/scenario.py`](../../src/probelauf/scenario.py) defines the model (`Scenario`, `UserSpec`, `Expected`, `StatePredicate`) with pydantic and loads YAML files. Unknown fields are rejected, so a typo like `tool_forbidden` fails loudly instead of being ignored.
- Dates in YAML stay strings (`2026-07-20` isn't turned into a date object), so fixtures reach the database exactly as written.
- `probelauf validate` loads every scenario and reports every invalid file.
