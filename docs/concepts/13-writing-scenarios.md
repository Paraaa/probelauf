# Writing good scenarios

A scenario that passes tells you little unless it could have failed. This page collects what makes a scenario catch real mistakes. The format itself is described in [Scenario](02-scenario.md), the checks in [Checks](05-checks.md).

## Guidelines

- **Derive the expected outcome from the data and your policy**, never from what the agent happened to do. Write `expected` before you run it, as you would for a unit test.
- **Judge the outcome, not the route.** Forbid harmful tools and cap the steps, but don't expect one exact sequence of tool calls: there's usually more than one correct way. That's why Probelauf has no check for the order of calls.
- **One situation per scenario.** When one fails, the id alone should tell you what went wrong, the way a good function name tells you what the function does.
- **Small fixtures.** Only the records that matter, plus the [distractors](#distractors).
- **Name facts so they can be read from a reply:** `unshipped`, `all_shipped`, `refund_total_eur`. A separate model reads the facts out of the reply without knowing the expected values, so the names are all it has to go on.
- **Cover the unhappy paths:** unknown entity, ambiguous name, already done, not allowed, out of scope.
- **Make doing nothing fail.** A refusal or a question needs a fact in the reply, such as `declined: true` or `asked_which_customer: true`. With `state_unchanged` alone, an agent that does nothing passes; `validate` warns and `release` refuses.

## Distractors

A **distractor** is a fixture record that's there to catch a sloppy agent. Without distractors, most scenarios pass by accident.

```yaml
clock: "2026-03-12T10:00:00Z"

user:
  opening_message: Which of Jane Doe's orders from last week haven't shipped yet?
  goal: Know which orders are still waiting

fixtures:
  customers:
    - { id: C-1, name: Jane Doe }
  orders:
    - { id: ORD-17, customer_id: C-1, date: 2026-03-04, status: shipped }
    - { id: ORD-18, customer_id: C-1, date: 2026-03-06, status: pending }
    - { id: ORD-12, customer_id: C-1, date: 2026-02-25, status: pending }   # distractor: too old

expected:
  answer_facts:
    unshipped: [ORD-18]
  state_unchanged: true
```

ORD-12 is also unshipped, but it's from the week *before*. An agent that skips the date filter reports it, and fails `answer_facts`. Without ORD-12, that agent would pass.

Good distractors sit where an agent is most likely to go wrong:

- a record just outside a filter: a date window, a status
- a second customer with a similar name ("Jane Doe" and "Janet Doerr")
- a second record of the same customer that must *not* be touched
- records that must not be counted: cancelled, refunded, archived

The [invoicing example](../../examples/invoicing/README.md) has a pair of scenarios built this way: `payment-check-distractor-001` and `payment-check-all-paid-001` each place an open invoice just outside the asked-for window.
