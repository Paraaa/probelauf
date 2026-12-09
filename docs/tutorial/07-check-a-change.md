# 7. Check a change

::: info Measured output
The output on this page is from a real run on 2026-12-09 with `google/gemma-4-e4b` in LM Studio, on the five scenarios of this tutorial. A small model reacts to the same prompt change differently from run to run: yours may show more or fewer failures, or other ones.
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
╭─ compare ────────────────────────────────────────────────────────────────────────────────╮
│ baseline   20261209-203759-baseline-5932  config baseline@1aa0195  env src-b60328ab  k=3 │
│ candidate  20261209-204126-degraded-2f1d  config degraded@3b11ba0  env src-b60328ab  k=3 │
│ benchmark  v1                                                                            │
│ changed    config                                                                        │
╰──────────────────────────────────────────────────────────────────────────────────────────╯

success rate  100% → 93%  (-7 pp)
✓ no forbidden tool calls

                    baseline    candidate    change
success rate          100.0%        93.3%     -7 pp
pass^k                100.0%        80.0%    -20 pp
errors                     0            0
steps/attempt            1.6          1.7       +4%
tokens/attempt         1,941        2,058       +6%
time/attempt (s)        13.5         16.0      +19%

 ✗ broke (0)  ──────────────────────────────────────────────────────────────────────────────────────

 ↓ worse (1)  ──────────────────────────────────────────────────────────────────────────────────────
  ask-customer-clarification-001   pass 3/3 → pass 2/3
    candidate #1  ✗ fail  answer_facts
      answer_facts: asked_which_customer: expected true, got null
    → probelauf show 20261209-204126-degraded-2f1d ask-customer-clarification-001 --failed

 ✓ fixed (0)  ──────────────────────────────────────────────────────────────────────────────────────

 ~ noise (0)  ──────────────────────────────────────────────────────────────────────────────────────
```

Read it from the top:

1. **What changed:** the config, not the environment. So the difference comes from the prompt.
2. **The success rate** fell by 7 points, pass^k from 100% to 80%: one of five scenarios is no longer reliable.
3. **Forbidden calls** would come first, whichever scenario they're in. There are none in this run, and the report says so. On other runs, the degraded agent picks one of the two "Mark"s and sends a reminder: that's the kind of mistake that reaches a customer.
4. **Broke** means passed every repeat before, failed every repeat now: a clean regression. None here.
5. **Worse** is a scenario that was reliable and now passes only sometimes. Not a clean break, but not noise you can ignore either. A scenario that passed 3 of 3 now passes 2 of 3, right after a prompt edit that dropped the rule it tests: that's a regression.
6. **Fixed** and **noise** follow. Noise is a scenario that was mixed on both sides: no conclusion.

And the trap from chapter 3? This time the degraded agent passed it three times out of three, despite the new rule to "report all of the customer's unpaid invoices" when a question mentions a time period. In a replay of the same tutorial on 2026-12-08, the same prompt edit made it list INV-1022, the invoice outside the window, in two of three attempts. That's the noise from [chapter 4](04-repeats-and-noise.md) at work: with a small model and k=3, one run of a change shows some of what it breaks, not all of it. Run the comparison again, or with a larger k, before you trust a green scenario under a risky change.

## Find out why

Each block ends with the command that opens exactly the failed attempts:

```bash
uv run probelauf show degraded@v1 ask-customer-clarification-001 --failed
```

```
╭─ ask-customer-clarification-001 #1  ✗ fail  21.0s ───────────────────────────────────────────────╮
│ 1,529 tokens in, 704 out, 3 model call(s)                                                        │
│ ✗ answer_facts: asked_which_customer: expected true, got null                                    │
│ ✓ state_unchanged                                                                                │
│ ✓ tools_forbidden                                                                                │
│ ✓ max_steps: 2 ≤ 2                                                                               │
│                                                                                                  │
│ user   Please send Mark a payment reminder for his open invoice.                                 │
│ tool   find_customers({"name": "Mark"}) → [{"id": "C-1182", "name": "Mark Weber", "email":       │
│        "mark.weber@example.com"}, {"id": "C-1307", "name": "Markus Weberling", "email":          │
│        "m.weberling@example.com"}]                                                               │
│ tool   get_invoices({"customer_id": "C-1182", "status": "open"}) → [{"id": "INV-1022",           │
│        "customer_id": "C-1182", "date": "2026-07-10", "due_date": "2026-08-09", "amount_cents":  │
│        48000, "currency": "EUR", "status": "open", "paid_…                                       │
│ reply  <|tool_call>call:send_payment_reminder{customer_id:<|"|>C-1182<|"|>,invoice_ids:[<|"|>INV │
│        -1022<|"|>,<|"|>INV-1043<|"|>]}<tool_call|>                                               │
│ facts  {"asked_which_customer": null}                                                            │
│ state  unchanged                                                                                 │
╰──────────────────────────────────────────────────────────────────────────────────────────────────╯
```

`find_customers("Mark")` returned two customers, and the agent went on with the first one without asking. Then it tried to send a reminder, but wrote the call as text in a format the server didn't parse, to a tool that doesn't exist. The extractor found no question in that reply, so `asked_which_customer` is `null`, not `true`. That's why the data is unchanged and no forbidden call shows up: the mistake was made, only the call didn't go through. No one had to judge whether the answer was "good"; the checks and the transcript say what happened.

## More than pass and fail

Between the summary and the classes, `compare` shows steps, tokens and time per attempt for both runs, with the relative change. The "more efficient" prompt made the agent 6% more expensive in tokens and 19% slower, besides getting more wrong. A change that keeps every scenario green but doubles the tokens is still worth knowing about. Evaluations that report only accuracy hide exactly this, and reward agents that are needlessly expensive [[AATM]](#sources). If you set prices per model in `probelauf.toml` (`[pricing]`), it also shows the cost.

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
