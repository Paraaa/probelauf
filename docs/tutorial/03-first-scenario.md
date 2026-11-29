# 3. A first scenario

::: warning Draft
The output is typical, not measured for this page yet.
:::

A **scenario** is one test case: what the world looks like, what the user asks, and what must be true afterwards. If you know unit tests, it's *arrange, act, assert*. You write two now: a question and an action.

## A question with a trap

Create `.probelauf/scenarios/payment-check-distractor-001.yaml`:

<<< @/../examples/invoicing/.probelauf/scenarios/payment-check-distractor-001.yaml

Read it top to bottom:

- **`clock`** freezes "now" at 14 October. Three months back is 14 July.
- **`fixtures`** is the whole world for this test: one customer, three invoices. `reset` loads exactly these rows, nothing else.
- **INV-1022 is the trap.** It's open, but from 10 July, just outside the window. An agent that ignores the date range reports two unpaid invoices and fails. A scenario without such a **distractor** can be passed by an agent that doesn't do the hard part; see [Writing good scenarios](../concepts/13-writing-scenarios.md).
- **`expected`** holds the checks. All of them must pass.

| Check | Asks |
|---|---|
| `answer_facts` | Does the reply say that INV-1043 is unpaid, and that not everything is paid? |
| `state_unchanged` | Is the data exactly as before? A question changes nothing. |
| `tools_forbidden` | Did the agent stay away from the two tools that write? |
| `max_steps` | Did it need at most six tool calls? |

### How a reply becomes facts

The agent answers in prose, something like *"Mark Weber has one unpaid invoice from the past three months: INV-1043 (€899.00)."* To check that, a second model, the **extractor**, reads the reply and fills in `unpaid` and `all_paid`. It never sees the expected values, only the field names. Code then compares what it read with what you wrote: `[INV-1043]` against `[INV-1043]`, as sets.

That's the only place a model is involved in grading, and it only reads; it doesn't judge. The truth comes from you and from the data. τ-bench grades the same way, by the database state at the end of the conversation instead of a model's opinion [[TAU]](#sources). [Checks](../concepts/05-checks.md) has the details.

## An action

Questions are half the work an agent does. The other half changes things. Create `.probelauf/scenarios/mark-paid-001.yaml`:

<<< @/../examples/invoicing/.probelauf/scenarios/mark-paid-001.yaml

`end_state` replaces `state_unchanged`: it says which rows must look how afterwards. Note two things:

- **`paid_at` is exact.** The server takes the time from the frozen clock, so the expected value is the clock itself. Without a frozen clock you couldn't write this check.
- **The checks also cover what must *not* change.** Mark Weber's other open invoice and the invoice of a customer with a similar name stay open, and no reminder goes out. The outbox check is where the snapshot's flattened `kind` column pays off.

## Run them

```bash
uv run probelauf validate
uv run probelauf run -c baseline -k 1
```

Without `-b`, this is a **draft run** over the current scenarios: the way to try scenarios while you write them. Probelauf starts the server, resets it before each attempt and prints one line per attempt:

```
run 20261129-101500-baseline-3f2a: 2 scenario(s) × 1, config baseline
mark-paid-001                 #1  pass  8.7s
payment-check-distractor-001  #1  pass  11.2s

20261129-101500-baseline-3f2a: success rate 100%, pass^k 100%, 0 error(s)
```

## Look inside

A pass tells you little. Look at what happened:

```bash
uv run probelauf show baseline@draft payment-check-distractor-001
```

`baseline@draft` means "the newest draft run of config `baseline`". `show` prints each check with its reason, every tool call with arguments and result, the reply, the facts the extractor read, and the change in the data. Check that the agent called `get_current_date` and filtered by date, and that the extractor read `unpaid: [INV-1043]`.

Now break the scenario on purpose, to see what a failure looks like. Change `unpaid: [INV-1043]` to `unpaid: [INV-1043, INV-1022]` and run again:

```bash
uv run probelauf run -c baseline -k 1 --only payment-check-distractor-001
```

```
payment-check-distractor-001  #1  fail  10.9s  failed: answer_facts
```

`show` now gives the reason: `unpaid: expected {INV-1022, INV-1043}, got {INV-1043}`. Undo the change.

::: tip When a scenario fails
Decide which side is wrong before you change anything. If the agent made a mistake, the scenario did its job: keep it. If the scenario expects something the user didn't ask for, fix the scenario. Never weaken a scenario just to make the agent pass.
:::

## Sources

- **[TAU]** Yao, Shinn, Razavi, Narasimhan. *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains.* 2024. [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)

All sources: [References](../references.md).

**Next:** [run it more than once](04-repeats-and-noise.md).
