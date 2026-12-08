# 4. Repeats and noise

::: info Measured output
The output on this page is from a real run on 2026-12-08 with `google/gemma-4-e4b` in LM Studio. Your run ids, timings and the agent's wording will differ.
:::

Your agent passed both scenarios. Run them once more and it might not. A language model doesn't give the same answer every time, even at temperature 0: the server batches requests, and small numeric differences change which token wins. One pass proves that the agent *can* solve a scenario, not that it *does*.

## Run each scenario k times

```bash
uv run probelauf run -c baseline -k 5
```

Before each of the five attempts per scenario, the environment is reset, so every attempt starts from the same world. The summary at the end has two numbers:

```
20261208-193433-baseline-5d77: success rate 100%, pass^k 100%, 0 error(s)
```

| Metric | Means |
|---|---|
| success rate | passed attempts / valid attempts |
| pass^k | scenarios that passed **every** repeat / scenarios |

Both scenarios passed all five times, so both numbers are 100%. On the full invoicing benchmark of the repository (16 scenarios, k=3, same model and day) they differ: 47 of 48 attempts passed, a success rate of 97.9%, but one scenario failed once, so only 15 of 16 passed every repeat, a pass^k of 93.8%.

The success rate says the agent is good *on average*. pass^k says how many scenarios it handles *reliably*, and that's what your users see: a support agent that gets a payment wrong one time in five is not one you'd ship. τ-bench introduced pass^k for exactly this reason and found that agents which look strong on a single try drop sharply when they must succeed every time [[TAU]](#sources).

## Find the flaky one

```bash
uv run probelauf show baseline@draft --failed
```

`--failed` shows only the attempts that didn't pass, across the whole run. In this run there are none, and `show` says `no matching attempts`. A small local model at temperature 0 often gives the same answer to the same input: here, even the timings and token counts of the five repeats were nearly identical. Don't count on that. A different server, a model update or a longer conversation is enough to change it.

In the repository's benchmark, the one scenario that failed once is a reminder for a customer the user had just picked. Two times out of three the agent sent it; once it asked *"Would you like me to send a payment reminder for this invoice?"* and stopped, with nothing in the outbox. A second baseline run gave the same 2 of 3.

A scenario like this is called **noise**: it passes sometimes. Software tests have the same problem under the name *flaky tests* [[FLAKY]](#sources), and the cure is the same: don't trust one run, and don't treat one red result as a regression. In [chapter 7](07-check-a-change.md), `compare` uses exactly this. A scenario only counts as **broke** if it passed every repeat before and failed every repeat after; anything in between is noise.

To look closer at one noisy scenario, run it alone with more repeats:

```bash
uv run probelauf run -c baseline -k 10 --only mark-paid-001
```

Here all ten passed, in 7 to 9 seconds each.

## How many repeats?

More repeats tell noise from regressions better, but cost time and tokens. `k = 3` (the default in `probelauf.toml`) is a reasonable start for a small local model; raise it for scenarios that matter most, or when `compare` reports a lot of noise. The run summary and `compare` also show tokens and time per attempt, so you see what a repeat costs.

## Errors are not failures

Stop your model server and run again:

```bash
uv run probelauf run -c baseline -k 1
```

```
run 20261208-193845-baseline-1a63: 2 scenario(s) × 1, config baseline
mark-paid-001                #1  error 1.2s  AgentError: APIConnectionError: Connection error.
payment-check-distractor-001 #1  error 1.4s  AgentError: APIConnectionError: Connection error.

20261208-193845-baseline-1a63: success rate –, pass^k –, 2 error(s)
```

The attempts are `error`, not `fail`. Both numbers are `–`: errors are left out of them, and there is nothing else to count. Probelauf separates "the agent got it wrong" from "something around the agent broke": an unreachable model, a database that didn't reset, an extractor that returned garbage. Errors never count against the agent, and `compare` warns when there are so many that a comparison doesn't hold. Start the server again.

## Sources

- **[TAU]** Yao, Shinn, Razavi, Narasimhan. *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains.* 2024. [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)
- **[FLAKY]** Luo, Hariri, Eloussi, Marinov. *An Empirical Analysis of Flaky Tests.* FSE 2014. [doi:10.1145/2635868.2635920](https://doi.org/10.1145/2635868.2635920)

All sources: [References](../references.md).

**Next:** [let Probelauf draft scenarios for you](05-drafting.md).
