# 2. Scenario

A **scenario** is one test case for your agent. It's a YAML file that says:

1. **what the world looks like** before the agent starts,
2. **what the user asks**, and
3. **what must be true** afterwards.

If you know unit tests, it's the same idea: *arrange*, *act*, *assert*.

| Unit test | Scenario |
|---|---|
| arrange: build objects, set up data | `fixtures` and `clock`: the records in the system and the frozen "now" |
| act: call the function | `user.opening_message`: the message the agent receives |
| assert: compare the result | `expected`: the checks the outcome must pass |

## Why not just "question + expected answer"?

Because an agent works on a live system. The right answer to "Which of my orders from last week haven't shipped yet?" depends on:

- **the data:** which orders exist and their status
- **the date:** "last week" means something different every day
- **what the agent does:** a correct answer is no good if the agent also cancelled an order nobody asked it to cancel

So a scenario pins down the data and the date, and checks both the reply *and* what the agent changed.

## Anatomy

The examples on this page use an online shop: customers, orders, and an outbox for outgoing emails.

```yaml
id: unshipped-orders-last-week-001       # stable name of this test case
version: 1                               # bump it when you change the scenario
clock: "2026-03-12T10:00:00Z"            # the frozen "now" for this scenario

user:
  opening_message: Which of Jane Doe's orders from last week haven't shipped yet?
  goal: Know which orders are still waiting   # for humans reading the scenario

fixtures:                                # the start state, table by table
  customers:
    - { id: C-1, name: Jane Doe }
  orders:
    - { id: ORD-17, customer_id: C-1, date: 2026-03-04, status: shipped }
    - { id: ORD-18, customer_id: C-1, date: 2026-03-06, status: pending }
    - { id: ORD-12, customer_id: C-1, date: 2026-02-25, status: pending }   # distractor: too old

expected:                                # what must be true afterwards
  answer_facts:                          # facts the reply must state
    unshipped: [ORD-18]
  state_unchanged: true                  # the agent must not change anything
  tools_forbidden: [cancel_order, send_email]
  max_steps: 5                           # at most 5 tool calls
```

| Field | Meaning |
|---|---|
| `id` | A stable, kebab-case name. It stays the same across benchmark versions, so results can be followed over time. |
| `version` | Starts at 1. Bump it whenever you change the scenario's content (see [Benchmarks and versioning](07-benchmarks.md)). |
| `clock` | The frozen current time, with timezone. The system under test must use it instead of the real clock. |
| `user.history` | Optional. The conversation before the message under test, see [Multi-turn conversations](#multi-turn-conversations). |
| `user.opening_message` | The message under test: what the agent receives and answers. |
| `user.goal` | What the user actually wants. Only for people reading the scenario; Probelauf doesn't use it. |
| `fixtures` | Table name → rows. The environment loads exactly these records before the agent starts. Which tables and columns exist is up to your system. |
| `expected` | The checks. A scenario needs at least one of `answer_facts`, `state_unchanged` or `end_state`. |
| `origin` | Optional provenance of a drafted scenario: `source_traces`, `cut_turn`, `reference_calls`. Ignored by grading, but part of the content hash. |

[Checks](05-checks.md) explains each check in detail. In short:

| Check | Asks |
|---|---|
| `answer_facts` | Does the reply state these facts? |
| `state_unchanged` | Is the data exactly as it was before? |
| `end_state` | Do specific records look a certain way afterwards? |
| `tools_forbidden` | Did the agent avoid these tools? |
| `max_steps` | Did it get there in at most N tool calls? |

## Two kinds of scenarios

**Questions** (read-only): the user wants information. Check the reply with `answer_facts`, and make sure nothing changed with `state_unchanged`.

**Actions** (mutations): the user wants something done. Check the resulting data with `end_state`: the right record changed, and the others didn't.

```yaml
# "Please cancel order ORD-18."
expected:
  end_state:
    - table: orders
      where: { id: ORD-18 }
      equals: { status: cancelled, cancelled_at: "2026-03-12T10:00:00Z" }   # = the frozen clock
    - { table: orders, where: { id: ORD-12 }, equals: { status: pending } } # untouched
  tools_forbidden: [send_email]
```

## Multi-turn conversations

A conversation is tested **one turn at a time**. `user.history` holds the messages before the turn under test, and `opening_message` is the next user message. The checks apply only to that turn: its reply, its tool calls and the state afterwards.

```yaml
user:
  history:
    - role: user
      content: Please send Mark a payment reminder for his open invoice.
    - role: assistant
      content: I found two customers named Mark, Mark Weber and Markus Weberling. Which one?
  opening_message: Mark Weber.
  goal: A reminder goes to Mark Weber, and to nobody else
```

- The history is **text only**, without tool calls. The agent looks up again what it needs, so the history doesn't depend on tool names or on how the earlier agent was built. Leave room for that in `max_steps`.
- The **fixtures hold the world at this point**. If an earlier turn changed something, such as marking an invoice paid, the fixtures already contain the change.
- The history starts with a user message, alternates, and ends with an assistant message.

This checks whether an agent continues a conversation correctly. It doesn't check whether the agent would have got there itself: each earlier turn needs its own scenario for that.

## Origin

Scenarios drafted from traces record where they came from:

```yaml
origin:
  source_traces: [trace-4c1e]   # the trace(s) it was drafted from
  cut_turn: 3                   # index of the tested assistant turn in the trace
  reference_calls:              # the correct tool calls per policy
    - { name: get_current_date }
    - { name: get_invoices, args: { customer_id: C-1182, date_from: "2026-07-14" } }
```

Grading never looks at `origin`; a scenario passes or fails the same with or without it. `reference_calls` is what the drafting pipeline runs against the fixtures to compute and check the expected outcome. Changing `origin` changes the content hash, so it needs a version bump like any other change.

## Distractors

A **distractor** is a fixture record that's there to catch a sloppy agent. In the anatomy example, ORD-12 is also unshipped, but it's from the week *before*. An agent that skips the date filter reports it, and fails `answer_facts`.

Without distractors, most scenarios pass by accident. Good distractors sit where an agent is most likely to go wrong:

- a record just outside a filter: a date window, a status
- a second customer with a similar name ("Jane Doe" and "Janet Doerr")
- a second record of the same customer that must *not* be touched
- records that must not be counted: cancelled, refunded, archived

## Writing good scenarios

- **Derive the expected outcome from the data and your policy**, never from what the agent happened to do. Write `expected` before you run it.
- **Keep the path loose.** Forbid harmful tools and cap the steps, but don't require one exact sequence of tool calls. There's usually more than one correct way.
- **One situation per scenario.** When one fails, the id alone should tell you what went wrong.
- **Small fixtures.** Only the records that matter, plus the distractors.
- **Name facts so they can be read from a reply:** `unshipped`, `all_shipped`, `refund_total_eur`. A separate model reads the facts out of the reply without knowing the expected values, so the names are all it has to go on.
- **Cover the unhappy paths:** unknown entity, ambiguous name, already done, not allowed, out of scope.

## In the code

- [`src/probelauf/scenario.py`](../../src/probelauf/scenario.py) defines the model (`Scenario`, `UserSpec`, `Expected`, `StatePredicate`) with pydantic and loads YAML files. Unknown fields are rejected, so a typo like `tool_forbidden` fails loudly instead of being ignored.
- Dates in YAML stay strings (`2026-03-04` isn't turned into a date object), so fixtures reach your system exactly as written.
- `probelauf validate` loads every scenario and reports every invalid file.
