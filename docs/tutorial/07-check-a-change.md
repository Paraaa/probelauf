# 7. Check a change

::: warning Draft
The report below is modelled on the invoicing benchmark `v1` (ten scenarios, `google/gemma-4-e4b`, 2026-11-08), with the scenario ids from this tutorial; yours depend on your scenarios, the drafter and the model. They will be replaced by the run from step 7.
:::

This is what Probelauf is for: you change something about your agent and want to know what it broke before your users find out. The change here is a prompt edit that sounds reasonable.

## Make the agent worse

Somebody on the team finds the agent slow and asks too many questions. Create `.probelauf/configs/degraded.yaml` from a copy of `baseline.yaml` and make it "more efficient":

<<< @/../examples/invoicing/.probelauf/configs/degraded.yaml

Compared to the baseline, it drops two rules (call `get_current_date` for relative dates; ask when a name is ambiguous) and adds two that sound helpful. Before you run anything, guess which of your scenarios it will break.

## Run and compare

```bash
uv run probelauf run -c degraded -b v1 -k 3
uv run probelauf compare baseline@v1 degraded@v1
```

Both runs are on the same benchmark, so they can be compared scenario by scenario. A typical report starts like this:

```
success    100% → 67% (-33 pp)
forbidden  ambiguous-customer-reminder-001 #1  send_reminder({"invoice_id": "INV-1043"})

broke (2)
  ambiguous-customer-reminder-001  pass 3/3 → pass 0/3
  payment-check-distractor-001     pass 3/3 → pass 0/3
    candidate #1  fail  answer_facts
      answer_facts: unpaid: expected {INV-1043}, got {INV-1022, INV-1043}
    → probelauf show 20261129-111500-degraded-07f3 payment-check-distractor-001 --failed

worse (1)
  unpaid-invoices-no-date-filter-001  pass 3/3 → pass 1/3
```

Read it from the top:

1. **The success rate** fell by a third.
2. **Forbidden calls** come first, whichever scenario they're in: the degraded agent picked one of two "Mark"s without asking and sent him a reminder. That's the kind of mistake that reaches a customer.
3. **Broke** means passed every repeat before, failed every repeat now. That's a regression, not bad luck.
4. **Worse** is a scenario that was reliable and now passes only sometimes. Not a clean break, but not noise you can ignore either.
5. **Fixed** and **noise** follow. Noise is a scenario that was mixed on both sides: no conclusion.

The trap from chapter 3 did its job: the "report everything anyway" rule made the agent list INV-1022, the invoice outside the window.

## Find out why

Each block ends with the command that opens exactly the failed attempts:

```bash
uv run probelauf show degraded@v1 ambiguous-customer-reminder-001 --failed
```

You see the tool calls (`find_customers("Mark")` returned two customers, then `send_reminder` went to the first), the reply, and the diff of the data: a new row in `outbox`. No one had to judge whether the answer was "good". The data says what happened.

## More than pass and fail

Below the classes, `compare` shows steps, tokens and time per attempt for both runs, with the relative change. A change that keeps every scenario green but doubles the tokens is still worth knowing about. Evaluations that report only accuracy hide exactly this, and reward agents that are needlessly expensive [[AATM]](#sources). If you set prices per model in `probelauf.toml` (`[pricing]`), it also shows the cost.

## Change the system, not the prompt

The same workflow tests changes to the system itself, such as a rewritten tool description. Keep the config, change `invoicing_example/server.py`, and run `baseline` on `v1` again. Both runs are then `baseline@v1`, so name the older one by its id (`probelauf runs` lists them):

```bash
uv run probelauf runs -c baseline -b v1
uv run probelauf compare <older run id> baseline@v1
```

The report says `changed environment`, because the adapter's `version()` changed with the code.

## Sources

- **[AATM]** Kapoor, Stroebl, Siegel, Nadgir, Narayanan. *AI Agents That Matter.* 2024. [arXiv:2407.01502](https://arxiv.org/abs/2407.01502)

All sources: [References](../references.md).

**Next:** [where to go from here](08-next-steps.md).
