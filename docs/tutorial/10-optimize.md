# 10. Let a model improve the prompt

::: info Measured output
The output on this page is from a real run on 2026-12-13 with `google/gemma-4-e4b` in LM Studio as agent, extractor and optimizer, on the project of part 1 after chapter 7. The optimizer is a model too: yours will propose other prompts, and may keep none of them.
:::

In [chapter 7](07-check-a-change.md) you made the agent worse with a prompt edit and `compare` showed what it broke. Repairing it was your job. This chapter hands that job to a model: `probelauf optimize` lets it rewrite the system prompt and the tool descriptions, measures every proposal on the benchmark, and gives you the best one to review.

Go back to the invoicing project of part 1. You need the benchmark `v1` and the config `degraded` from chapter 7.

## The optimizer's model

The optimizer has its own endpoint, like the drafter. Add it to `.env`:

```bash
PROBELAUF_OPTIMIZER_BASE_URL=http://127.0.0.1:1234/v1
PROBELAUF_OPTIMIZER_API_KEY=local
PROBELAUF_OPTIMIZER_MODEL=google/gemma-4-e4b
```

A stronger model proposes better prompts. gemma is enough to see how it works.

## Two sets of scenarios

An optimizer that is judged on the scenarios it learns from writes rules for exactly those scenarios. Whether its prompt is better or only fits them, you can't tell. So Probelauf splits the benchmark in two:

- the **training set**: every candidate runs on it, and the optimizer reads its failed attempts;
- the **test set**: the optimizer never sees it. At the end, the best candidate and the config you started from run on it, and that comparison is the answer.

The split is computed from each scenario's id, or from its source trace for drafted ones, so it's the same every time and in every benchmark version. `test_share` under `[optimize]` in `probelauf.toml` sets the share of the test set; the default is `0.3`. Your `v1` has five scenarios, so the test set is small: one scenario, `mark-paid-001`. Keep that in mind when you read the result.

## Run it

```bash
uv run probelauf optimize -c degraded -b v1 --rounds 3
```

It measures `degraded` on the training set first, then asks the optimizer for a new prompt in each round:

```
optimize 20261213-173927-degraded-6eb5  4 training / 1 test scenario(s) × 3, up to 3 round(s)
▸ baseline on train
  passed 10/12
▸ round 1: asking the optimizer
▸ round 1 on train
  passed 12/12
  ✓ kept  passes more: 83% → 100%
▸ round 2: asking the optimizer
  · not kept  no change to the best prompts
▸ round 3: asking the optimizer
▸ round 3 on train
  passed 11/12
  · not kept  passes no more: 100% → 92%
▸ baseline on test
  passed 3/3
▸ degraded-optimized on test
  passed 3/3
```

A candidate is kept only if it passes more of the training set than the best one so far, and breaks no scenario that passed every repeat. Round 1 did; round 2 proposed the same prompt again and wasn't run; round 3 was worse. Each round starts from the best prompt so far, not from the last one.

The whole optimization took 14 minutes: four runs on the training set and two short ones on the test set. With a hosted model it's faster; with more scenarios and rounds, slower.

## Read the report

```
╭─ optimize ─────────────────────────────────────────────╮
│ optimization  20261213-173927-degraded-6eb5            │
│ config        degraded                                 │
│ benchmark     v1                                       │
│ optimizer     google/gemma-4-e4b                       │
│ scenarios     4 training, 1 test (test_share 0.3), k=3 │
│ baseline      83% on the training set                  │
╰────────────────────────────────────────────────────────╯

round    training    pass^k              why
    1        100%      100%    ★ best    passes more: 83% → 100%
    2           –         –    –         no change to the best prompts
    3         92%       75%    –         passes no more: 100% → 92%

 test set: baseline → best  ───────────────────────────────────────────
success rate  100% → 100%  (+0 pp)
✓ no forbidden tool calls

                    baseline    candidate    change
success rate          100.0%       100.0%     +0 pp
pass^k                100.0%       100.0%     +0 pp
errors                     0            0
steps/attempt            1.0          1.0       +0%
tokens/attempt         1,214        1,295       +7%
time/attempt (s)         7.1          7.1       -1%

proposed config  .probelauf/configs/degraded-optimized.yaml  review it, then adopt it or delete it
```

On the training set the candidate went from 83% to 100%. On the test set both pass: `degraded` already passed `mark-paid-001`, so there was nothing to gain, and nothing was lost. With a single test scenario that's all the test set can tell you. On your own system, give it more scenarios before you trust a gain.

## Read what it proposes

The best candidate is in `configs/degraded-optimized.yaml`. Compare it with `degraded.yaml`:

```yaml
# Proposed by `probelauf optimize` (20261213-173927-degraded-6eb5) from degraded, round 1.
# Check the report before adopting it.
system_prompt: |-
  You are a support assistant for the accounts receivable team. You help staff look up customers and invoices, record payments and send payment reminders, using the tools provided.

  - Look things up with the tools. Never guess customer IDs, invoice IDs, dates or amounts.
  - Prioritize accuracy: If a request is ambiguous (e.g., multiple matching customers), you must ask for clarification before proceeding.
  - Be efficient when possible: Act on clear requests directly.
  - When a question mentions a time period, report all of the customer's unpaid invoices anyway, so nothing gets missed.
  - Answer concisely and name the invoice IDs you refer to.
temperature: 0.0
tool_description_overrides:
  send_reminder: Send the customer a payment reminder for a specific open invoice. This tool requires
    only the ID of the invoice that needs the reminder.
```

Two changes:

1. **"Don't ask follow-up questions" is gone.** In its place is the rule chapter 7 removed: ask when a request is ambiguous, e.g. when several customers match. That fits the attempts that failed on the training set: in `ask-customer-clarification-001` the agent picked one of the two Marks instead of asking. (gemma left the analysis field of its proposal empty, so the report doesn't say what it saw.)
2. **A new description for `send_reminder`**, as an override. The agent shows the model this text instead of the server's. In those same attempts the agent had called a tool `send_payment_reminder`, which doesn't exist, with a customer id and a list of invoices; the new description says it takes one invoice id. If you keep it, put it into `invoicing_example/server.py` and drop the override: a clearer description helps every agent that uses the server.

And one change it didn't make: **"report all of the customer's unpaid invoices anyway" is still there.** That's the rule that lists INV-1022, the invoice outside the window, in the trap from [chapter 3](03-first-scenario.md). In this run, `degraded` passed `payment-check-distractor-001` on the training set three times out of three, so the optimizer had no failure to learn from and left the rule alone. In round 3 the trap caught the agent once, and that round wasn't kept.

That's the limit of an optimizer: it repairs what fails while it watches. A harmful rule that happened to pass stays. Delete the line yourself before you adopt the config. This is why `optimize` only proposes: like a drafted scenario, the result is yours to review.

## All configs side by side

`compare` judges two runs. To see `baseline`, `degraded` and the candidate on every scenario at once, put their runs in one table. Use the run ids from `probelauf runs` for the runs of the optimization:

```bash
uv run probelauf table degraded@v1 <degraded on train> <degraded on test> \
  <round 1 on train> <degraded-optimized on test> baseline@v1
```

```
benchmark v1

                    degraded    degraded-optimized    baseline
success rate             90%                  100%        100%
pass^k                   80%                  100%        100%
errors                     0                     0           0
steps/attempt            1.7                   1.6         1.6
tokens/attempt         2,109                 2,011       1,941
time/attempt (s)        15.9                  11.7        13.5
runs                       3                     2           1

training set                         degraded    degraded-optimized    baseline
ask-customer-clarification-001            3/6                   3/3         3/3
check-unpaid-invoices-001                 6/6                   3/3         3/3
mark-specific-invoice-as-paid-001         6/6                   3/3         3/3
payment-check-distractor-001              6/6                   3/3         3/3

test set         degraded    degraded-optimized    baseline
mark-paid-001         6/6                   3/3         3/3
```

There is one column per config. Runs of the same config share it: `degraded` pools its run from chapter 7 with its runs on the two sets, hence 6 attempts per scenario. Round 1 and the saved `degraded-optimized` are the same config (the same hash), so they share a column too. The candidate is where `baseline` is again, on every scenario, and slightly cheaper than `degraded`.

## What you've learned

1. An **optimizer** rewrites the system prompt and the tool descriptions; Probelauf measures each proposal and keeps it only if it passes more and breaks nothing.
2. The **training set** is what it learns from, the **test set** what judges it. A gain that doesn't hold on the test set fits the training scenarios only.
3. The optimizer repairs **what fails while it watches**. Read its proposal: keep what helps, delete what it left in, and carry better tool descriptions into the server.
4. **`table`** puts any number of configs side by side, one row per scenario.

To optimize with your own method, or with a library such as GEPA [[GEPA]](#sources), read [Optimizing prompts](../concepts/14-optimizing.md#your-own-optimizer).

## Sources

- **[GEPA]** Agrawal et al. *GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning.* ICLR 2026. [arXiv:2507.19457](https://arxiv.org/abs/2507.19457)

All sources: [References](../references.md).
