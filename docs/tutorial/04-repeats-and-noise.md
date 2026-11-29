# 4. Repeats and noise

::: warning Draft
The output on this page is illustrative. It will be replaced by a real run (model and date noted) from step 7.
:::

Your agent passed both scenarios. Run them once more and it might not. A language model doesn't give the same answer every time, even at temperature 0: the server batches requests, and small numeric differences change which token wins. One pass proves that the agent *can* solve a scenario, not that it *does*.

## Run each scenario k times

```bash
uv run probelauf run -c baseline -k 5
```

Before each of the five attempts per scenario, the environment is reset, so every attempt starts from the same world. The summary at the end has two numbers:

```
20261129-103000-baseline-9c1e: success rate 90%, pass^k 50%, 0 error(s)
```

| Metric | Means | Here |
|---|---|---|
| success rate | passed attempts / all attempts | 9 of 10 attempts passed |
| pass^k | scenarios that passed **every** repeat / scenarios | 1 of 2 scenarios passed all five times |

The success rate says the agent is good *on average*. pass^k says how many scenarios it handles *reliably*, and that's what your users see: a support agent that gets a payment wrong one time in five is not one you'd ship. τ-bench introduced pass^k for exactly this reason and found that agents which look strong on a single try drop sharply when they must succeed every time [[TAU]](#sources).

## Find the flaky one

```bash
uv run probelauf show baseline@draft --failed
```

`--failed` shows only the attempts that didn't pass, across the whole run. Read one: maybe the agent skipped `get_current_date` once and guessed the date, or the extractor read a total where you expected a list. Whatever it is, the same scenario passed in the other repeats.

A scenario like this is called **noise**: it passes sometimes. Software tests have the same problem under the name *flaky tests* [[FLAKY]](#sources), and the cure is the same: don't trust one run, and don't treat one red result as a regression. In [chapter 7](07-check-a-change.md), `compare` uses exactly this. A scenario only counts as **broke** if it passed every repeat before and failed every repeat after; anything in between is noise.

To look closer at one noisy scenario, run it alone with more repeats:

```bash
uv run probelauf run -c baseline -k 10 --only mark-paid-001
```

## How many repeats?

More repeats tell noise from regressions better, but cost time and tokens. `k = 3` (the default in `probelauf.toml`) is a reasonable start for a small local model; raise it for scenarios that matter most, or when `compare` reports a lot of noise. The run summary and `compare` also show tokens and time per attempt, so you see what a repeat costs.

## Errors are not failures

Stop your model server and run again:

```bash
uv run probelauf run -c baseline -k 1
```

```
mark-paid-001  #1  error  0.4s  AgentError: APIConnectionError: Connection error.
```

The attempt is an `error`, not a `fail`. Probelauf separates "the agent got it wrong" from "something around the agent broke": an unreachable model, a database that didn't reset, an extractor that returned garbage. Errors never count against the agent, and `compare` warns when there are so many that a comparison doesn't hold. Start the server again.

## Sources

- **[TAU]** Yao, Shinn, Razavi, Narasimhan. *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains.* 2024. [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)
- **[FLAKY]** Luo, Hariri, Eloussi, Marinov. *An Empirical Analysis of Flaky Tests.* FSE 2014. [doi:10.1145/2635868.2635920](https://doi.org/10.1145/2635868.2635920)

All sources: [References](../references.md).

**Next:** [let Probelauf draft scenarios for you](05-drafting.md).
