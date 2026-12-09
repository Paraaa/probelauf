# 4. Repeats and noise

::: info Measured output
The output on this page is from a real run on 2026-12-09 with `google/gemma-4-e4b` in LM Studio. Your run ids, timings and the agent's wording will differ.
:::

Your agent passed both scenarios. Run them once more and it might not. A language model doesn't give the same answer every time, even at temperature 0: the server batches requests, and small numeric differences change which token wins. One pass proves that the agent *can* solve a scenario, not that it *does*.

## Run each scenario k times

```bash
uv run probelauf run -c baseline -k 5
```

Before each of the five attempts per scenario, the environment is reset, so every attempt starts from the same world. The summary at the end has the two numbers that matter, in the `result` line:

```
╭─ run ─────────────────────────────────────────────────────────────────────╮
│ run        20261209-194706-baseline-fcef  complete                        │
│ config     baseline@1aa0195                                               │
│ benchmark  draft                                                          │
│ env        src-b60328abec97                                               │
│ extractor  google/gemma-4-e4b                                             │
│ k          5                                                              │
│ result     success rate 100%  pass^k 100%  errors 0                       │
│ usage      steps/attempt 2.0  tokens/attempt 2,347  time/attempt (s) 20.6 │
╰───────────────────────────────────────────────────────────────────────────╯
```

| Metric | Means |
|---|---|
| success rate | passed attempts / valid attempts |
| pass^k | scenarios that passed **every** repeat / scenarios |

Both scenarios passed all five times, so both numbers are 100%. On the full invoicing benchmark of the repository (16 scenarios, k=3, same model, measured on 2026-12-08) they differ: 47 of 48 attempts passed, a success rate of 97.9%, but one scenario failed once, so only 15 of 16 passed every repeat, a pass^k of 93.8%.

The success rate says the agent is good *on average*. pass^k says how many scenarios it handles *reliably*, and that's what your users see: a support agent that gets a payment wrong one time in five is not one you'd ship. τ-bench introduced pass^k for exactly this reason and found that agents which look strong on a single try drop sharply when they must succeed every time [[TAU]](#sources).

## Find the flaky one

```bash
uv run probelauf show baseline@draft --failed
```

`--failed` shows only the attempts that didn't pass, across the whole run. In this run there are none, and `show` says `no matching attempts`. A small local model at temperature 0 often gives the same answer to the same input: here, the repeats of each scenario took almost the same time (8.3 to 9.0 seconds, and about 23), except one that waited 73 seconds on the model server. Don't count on that. A different server, a model update or a longer conversation is enough to change it.

In the repository's benchmark, the one scenario that failed once is a reminder for a customer the user had just picked. Two times out of three the agent sent it; once it asked *"Would you like me to send a payment reminder for this invoice?"* and stopped, with nothing in the outbox. A second baseline run gave the same 2 of 3.

A scenario like this is called **noise**: it passes sometimes. Software tests have the same problem under the name *flaky tests* [[FLAKY]](#sources), and the cure is the same: don't trust one run, and don't treat one red result as a regression. In [chapter 7](07-check-a-change.md), `compare` uses exactly this. A scenario only counts as **broke** if it passed every repeat before and failed every repeat after; anything in between is noise.

To look closer at one noisy scenario, run it alone with more repeats:

```bash
uv run probelauf run -c baseline -k 10 --only mark-paid-001
```

Here all ten passed, in 8 to 9 seconds each.

## How many repeats?

More repeats tell noise from regressions better, but cost time and tokens. `k = 3` (the default in `probelauf.toml`) is a reasonable start for a small local model; raise it for scenarios that matter most, or when `compare` reports a lot of noise. The run summary and `compare` also show tokens and time per attempt, so you see what a repeat costs.

## Errors are not failures

Stop your model server and run again:

```bash
uv run probelauf run -c baseline -k 1
```

```
run 20261209-195203-baseline-c1f8  2 scenario(s) × 1, config baseline
⚠ error  mark-paid-001 #1  1.3s  AgentError: APIConnectionError: Connection error.
⚠ error  payment-check-distractor-001 #1  1.4s  AgentError: APIConnectionError: Connection error.
╭─ run ──────────────────────────────────────────────╮
│ run        20261209-195203-baseline-c1f8  complete │
│ config     baseline@1aa0195                        │
│ benchmark  draft                                   │
│ env        src-b60328abec97                        │
│ extractor  google/gemma-4-e4b                      │
│ k          1                                       │
│ result     success rate –  pass^k –  errors 2      │
│ errors     2× AgentError                           │
╰────────────────────────────────────────────────────╯
details: probelauf show 20261209-195203-baseline-c1f8 --failed
```

The attempts are `error`, not `fail`. Both numbers are `–`: errors are left out of them, and there is nothing else to count. Probelauf separates "the agent got it wrong" from "something around the agent broke": an unreachable model, a database that didn't reset, an extractor that returned garbage. Errors never count against the agent, and `compare` warns when there are so many that a comparison doesn't hold. Start the server again.

## Sources

- **[TAU]** Yao, Shinn, Razavi, Narasimhan. *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains.* 2024. [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)
- **[FLAKY]** Luo, Hariri, Eloussi, Marinov. *An Empirical Analysis of Flaky Tests.* FSE 2014. [doi:10.1145/2635868.2635920](https://doi.org/10.1145/2635868.2635920)

All sources: [References](../references.md).

**Next:** [let Probelauf draft scenarios for you](05-drafting.md).
