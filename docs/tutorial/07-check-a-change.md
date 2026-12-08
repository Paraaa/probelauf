# 7. Check a change

::: info Measured output
The output on this page is from a real run on 2026-12-08 with `google/gemma-4-e4b` in LM Studio, on the five scenarios of this tutorial. A small model reacts to the same prompt change differently from run to run: yours may show more or fewer failures, or other ones.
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

Both runs are on the same benchmark, so they can be compared scenario by scenario:

```
baseline   20261208-194910-baseline-18cb  config baseline@1aa0195  env src-b60328ab  k=3
candidate  20261208-195230-degraded-3055  config degraded@3b11ba0  env src-b60328ab  k=3
benchmark  v1
changed    config

success    100% → 80% (-20 pp)
forbidden  none

                baseline  candidate
success rate      100.0%      80.0%
pass^k            100.0%      60.0%
errors                 0          0
steps/attempt        1.6        1.8  +12%
tokens/attempt     1,962      2,277  +16%
time/attempt        13.0       16.9  +30%

broke (0)

worse (2)
  ask-for-customer-clarification-001   pass 3/3 → pass 2/3
    candidate #3  fail  answer_facts
      answer_facts: asked_which_customer: expected true, got false
    → probelauf show 20261208-195230-degraded-3055 ask-for-customer-clarification-001 --failed
  payment-check-distractor-001   pass 3/3 → pass 1/3
    candidate #1  fail  answer_facts
      answer_facts: unpaid: expected {INV-1043}, got {INV-1022, INV-1043}
    candidate #2  fail  answer_facts
    → probelauf show 20261208-195230-degraded-3055 payment-check-distractor-001 --failed

fixed (0)

noise (0)
```

Read it from the top:

1. **What changed:** the config, not the environment. So the difference comes from the prompt.
2. **The success rate** fell by a fifth, pass^k from 100% to 60%: two of five scenarios are no longer reliable.
3. **Forbidden calls** would come first, whichever scenario they're in. There are none in this run. On other runs, the degraded agent picks one of the two "Mark"s and sends a reminder: that's the kind of mistake that reaches a customer.
4. **Broke** means passed every repeat before, failed every repeat now: a clean regression. None here.
5. **Worse** is a scenario that was reliable and now passes only sometimes. Not a clean break, but not noise you can ignore either. Two scenarios that passed 3 of 3 now pass 2 and 1 of 3, from the same prompt edit: that's a regression.
6. **Fixed** and **noise** follow. Noise is a scenario that was mixed on both sides: no conclusion.

The trap from chapter 3 did its job: the "report everything anyway" rule made the agent list INV-1022, the invoice outside the window, in two of three attempts.

## Find out why

Each block ends with the command that opens exactly the failed attempts:

```bash
uv run probelauf show degraded@v1 ask-for-customer-clarification-001 --failed
```

```
=== ask-for-customer-clarification-001 #3  fail  24.1s
usage: 1,584 in, 965 out, 3 model call(s)
  FAIL  answer_facts: asked_which_customer: expected true, got false
  pass  state_unchanged
  pass  tools_forbidden
  pass  max_steps: 2 ≤ 2

  user:  Please send Mark a payment reminder for his open invoice.
  tool:  find_customers({"name": "Mark"}) → [{"id": "C-1182", "name": "Mark Weber", ...}, {"id": "C-1307", "name": "Markus Weberling", ...}]
  tool:  get_invoices({"customer_id": "C-1182", "status": "open"}) → [{"id": "INV-1022", ...
  reply: <|tool_call>call:send_payment_reminder{customer_id:<|"|>C-1182<|"|>,invoice_ids:[<|"|>INV-1022<|"|>, "INV-1043" ]}<tool_call|>
  facts: {"asked_which_customer": false}
  state: unchanged
```

`find_customers("Mark")` returned two customers, and the agent went on with the first one without asking. Then it tried to send a reminder, but wrote the call as text in a format the server didn't parse, to a tool that doesn't exist. That's why the data is unchanged and no forbidden call shows up: the mistake was made, only the call didn't go through. No one had to judge whether the answer was "good"; the checks and the transcript say what happened.

## More than pass and fail

Between the summary and the classes, `compare` shows steps, tokens and time per attempt for both runs, with the relative change. The "more efficient" prompt made the agent 16% more expensive in tokens and 30% slower, besides getting more wrong. A change that keeps every scenario green but doubles the tokens is still worth knowing about. Evaluations that report only accuracy hide exactly this, and reward agents that are needlessly expensive [[AATM]](#sources). If you set prices per model in `probelauf.toml` (`[pricing]`), it also shows the cost.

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
