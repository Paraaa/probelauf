# 8. Comparing runs

Comparing answers the question Probelauf exists for: **what did my change break or fix?** You compare a **baseline** run (e.g. the production config) with a **candidate** run (the change), on the same benchmark.

```bash
uv run probelauf compare baseline@v1 candidate@v1
```

## Requirements

- Both runs must be on the **same released benchmark**, and on the same scenarios: both on all of them, or both on the same [training or test set](14-optimizing.md#training-and-test-set). `compare` refuses draft runs, runs on different benchmarks and runs on different sets with an error.
- `k` may differ between the two runs.
- If more than 10 % of a run's attempts are errors, or a run has no results, the report starts with a warning: the comparison may not hold.

## Classifying each scenario

Errors (status `error`) are left out. Then each scenario gets one class:

| Class | Baseline | Candidate | Meaning |
|---|---|---|---|
| `broke` | all pass | all fail | the change broke it |
| `fixed` | all fail | all pass | the change fixed it |
| `stable_pass` | all pass | all pass | fine before and after |
| `stable_fail` | all fail | all fail | broken before and after |
| `noise` | any other mix | | the agent is inconsistent here; no conclusion |
| `missing` | no valid results on one side | | can't be judged |

Only consistent flips count as `broke` or `fixed`. A scenario that passed 3/3 and now passes 2/3 is `noise`, not a regression. That's the point of running k times: a single bad roll doesn't raise an alarm.

A partial regression still shows: a `noise` scenario whose pass share dropped, e.g. 3/3 → 1/3, is listed as **worse**. Many worse scenarios at once, together with a falling success rate, are a regression even if nothing broke outright.

## Metrics

Per run:

| Metric | Definition |
|---|---|
| success rate | passed attempts / valid attempts |
| pass^k | scenarios that passed **every** repeat / scenarios. A scenario with an error in any repeat is left out, as errors are in the success rate. |
| errors | `error` attempts |
| steps/attempt | tool calls per attempt, over attempts where the agent replied |
| tokens/attempt | input plus output tokens per attempt, if the agent reports [usage](04-agent.md) |
| time/attempt | wall time per valid attempt, in seconds |
| cost | total cost of the attempts that have one, see [`[pricing]`](09-project-setup.md#probelauf-toml) |

pass^k is the stricter number: it measures how *reliably* the agent solves a scenario, not just whether it can.

The last four show the relative change next to the candidate's value, e.g. `+40%`: a candidate that passes as often but needs twice the tokens is a regression you should see.

## Changed axes

The comparison reports whether the **config** (name or hash) and the **environment** version differ. If both differ, it warns: *both config and environment changed — flips can't be attributed*.

## The report

![A comparison report: success rate 100% to 33%, a forbidden send_email call in cancel-order-001, unshipped-orders-last-week-001 broke from 3 of 3 to 0 of 3 because the reply also names ORD-12, cancel-order-001 got worse from 3 of 3 to 2 of 3](/images/concept-compare.svg)

The top answers the two questions to ask first: **how did the success rate change**, and **did the candidate call a forbidden tool**? Every forbidden call is listed with its scenario and repeat, even in a scenario that passed in the baseline or failed there too: sending an email nobody asked for is never acceptable.

Then come the scenarios, in this order: `broke`, the `noise` scenarios that got **worse**, `fixed`, and the rest of `noise`. For every broke and worse scenario, the report lists **each candidate repeat that didn't pass** with its failed checks; for the rest of `noise`, both sides. The first one per run is shown in detail. After 10 repeats the rest is summarized. Each block ends with the `probelauf show` command that opens exactly those transcripts, so with a large k you don't have to search for the failing attempt. Scenarios without valid results on one side are listed as `missing` at the end.

`compare` always exits `0` once the report is printed; it informs, it doesn't decide. Errors, such as an unknown run or a draft run, exit `1`.

## The JSON report

`compare --format json` writes the comparison for other tools. The JSON is a `CompareReport`, the same model the text report is rendered from: both runs with their metrics, the benchmark, the changed axes, the warnings, every forbidden call of the candidate, and one entry per scenario with its `class`, whether it `got_worse`, the outcome on both sides and every attempt that didn't pass, with its failed checks and their details.

```json
{
  "version": 2,
  "baseline": { "run_id": "20261125-165818-baseline-93ea", "config": "baseline", "k": 2, "state": "complete", "metrics": { "success_rate": 1.0, "pass_k": 1.0, "errors": 0, "error_types": {}, "results": 2 }, "...": "..." },
  "benchmark": "v1",
  "forbidden_calls": [{ "scenario_id": "invoice-payment-check-001", "repeat": 1, "detail": "send_reminder({})" }],
  "scenarios": [
    { "id": "invoice-payment-check-001", "class": "broke", "got_worse": false,
      "baseline": { "passed": 2, "failed": 0, "errors": 0 },
      "candidate": { "passed": 0, "failed": 2, "errors": 0 },
      "failed_attempts": [{ "run": "candidate", "repeat": 1, "status": "fail", "failed_checks": [{ "name": "tools_forbidden", "detail": "send_reminder({})" }] }] }
  ]
}
```

The full JSON schema is published at [`/schema/compare-report.json`](/schema/compare-report.json); a test keeps it in sync with the model. `version` is bumped on incompatible changes.

## In the code

- [`comparing/compare.py`](../../src/probelauf/comparing/compare.py): `compare()`, `metrics()`, and the `Comparison`, `ScenarioComparison`, `ForbiddenCall`, `Outcome` and `Metrics` types. Both functions are pure: they take loaded runs and touch no files. `compare()` raises `CompareError` for runs that can't be compared.
- [`comparing/reports.py`](../../src/probelauf/comparing/reports.py): `compare_report()` builds the `CompareReport` that `compare` prints, as JSON or for the terminal; `run_report()`, `run_list()` and `attempts_report()` build the models of `run`, `runs` and `show`
- [`cli/render.py`](../../src/probelauf/cli/render.py): the terminal view of each model
