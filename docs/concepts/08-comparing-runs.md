# 8. Comparing runs

Comparing answers the question Probelauf exists for: **what did my change break or fix?** You compare a **baseline** run (e.g. the production config) with a **candidate** run (the change), on the same benchmark.

```bash
uv run probelauf compare baseline@v1 candidate@v1
```

## Requirements

- Both runs must be on the **same released benchmark**. Draft runs, or runs on different benchmarks, make the comparison invalid.
- `k` may differ between the two runs.

## Classifying each scenario

Errors (`env_error`, `harness_error`) are left out. Then each scenario gets one class:

| Class | Baseline | Candidate | Meaning |
|---|---|---|---|
| `broke` | all pass | all fail | the change broke it |
| `fixed` | all fail | all pass | the change fixed it |
| `stable_pass` | all pass | all pass | fine before and after |
| `stable_fail` | all fail | all fail | broken before and after |
| `noise` | any other mix | | the agent is inconsistent here; no conclusion |
| `missing` | no valid results on one side | | can't be judged |

Only consistent flips count as `broke` or `fixed`. A scenario that passed 3/3 and now passes 2/3 is `noise`, not a regression. That's the point of running k times: a single bad roll doesn't raise an alarm.

## Metrics

Per run:

| Metric | Definition |
|---|---|
| success rate | passed attempts / valid attempts |
| pass^k | scenarios that passed **every** repeat / scenarios. An error counts as not passed. |
| errors | `env_error` + `harness_error` attempts |
| steps/attempt | tool calls per attempt, over attempts where the agent replied |
| tokens/attempt | input plus output tokens per attempt, if the agent reports [usage](04-agent.md) |
| time/attempt | wall time per valid attempt, in seconds |
| cost | total cost of the attempts that have one, see [`[pricing]`](09-project-setup.md#probelauf-toml) |

pass^k is the stricter number: it measures how *reliably* the agent solves a scenario, not just whether it can.

The last four show the relative change next to the candidate's value, e.g. `+40%`. They don't affect the gate yet: a candidate that passes as often but needs twice the tokens is a regression you should see, but whether it should fail CI is a decision for later.

## Changed axes

The comparison reports whether the **config** (name or hash) and the **environment** version differ. If both differ, it warns: *both config and environment changed — flips can't be attributed*.

## The report

```
baseline   20260312-100000-baseline-6f1d  config baseline@1aa0195  env a1b2c3d4e5f6  k=3
candidate  20260312-110000-candidate-1723  config candidate@c1fd546  env a1b2c3d4e5f6  k=3
benchmark  v1
changed    config

                baseline  candidate
success rate      100.0%       0.0%
pass^k            100.0%       0.0%
errors                 0          0

broke (1)
  unshipped-orders-last-week-001   pass 3/3 → pass 0/3
    candidate #1  fail  answer_facts
      answer_facts: unshipped: expected {ORD-18}, got {ORD-12, ORD-18}
    candidate #2  fail  answer_facts
    candidate #3  fail  answer_facts
    → probelauf show 20260312-110000-candidate-1723 unshipped-orders-last-week-001 --failed

fixed (0)

noise (1)
  cancel-order-001   pass 3/3 → pass 2/3
    candidate #2  fail  tools_forbidden
      tools_forbidden: send_email({"order_id": "ORD-18"})
    → probelauf show 20260312-110000-candidate-1723 cancel-order-001 --failed

decision   2 block
  - cancel-order-001 called a forbidden tool in #2: send_email({"order_id": "ORD-18"})
```

For every `broke` and `noise` scenario, the report lists **each repeat that didn't pass**, on both sides, with its failed checks. The first one per run is shown in detail. After 10 repeats the rest is summarized. Each block ends with the `probelauf show` command that opens exactly those transcripts, so with a large k you don't have to search for the failing attempt.

## The gate

`probelauf gate` prints the same report and then **exits with a decision code**, so CI can act on it:

| Code | Name | When (the first matching rule wins) |
|---|---|---|
| `3` | invalid | the comparison is invalid, more than 10% of the candidate's attempts are errors, or a scenario is `missing` |
| `2` | block | any candidate attempt called a forbidden tool. The reason names the scenario, the repeats and the call. |
| `1` | review | any scenario is `broke` |
| `0` | pass | otherwise |

```bash
uv run probelauf gate baseline@v1 candidate@v1
echo $?        # 0, 1, 2 or 3
```

- **block** is stricter than **review**: calling a forbidden tool, such as sending an email nobody asked for, is treated as unacceptable even if the scenario passed in the baseline, or failed there too.
- **invalid** means the comparison can't be trusted, so CI shouldn't read anything into it. Errors while loading the runs (unknown run, no matching run) also exit `3`.
- `noise` alone never fails the gate.

## The JSON report

`compare` and `gate` take `--format md` for a pull request comment and `--format json` for other tools. The JSON is a `GateReport`: the decision (`code`, `name`, `reasons`), both runs with their metrics, the changed axes, warnings and invalid reasons, and one entry per scenario with its `class`, the outcome on both sides and every attempt that didn't pass. The exit code is the same in every format.

```json
{
  "version": 1,
  "decision": { "code": 2, "name": "block", "reasons": ["invoice-payment-check-001 called a forbidden tool in #1, #2: send_reminder({})"] },
  "baseline": { "run_id": "20261125-165818-baseline-93ea", "config": "baseline", "k": 2, "metrics": { "success_rate": 1.0, "pass_k": 1.0, "errors": 0, "results": 2 }, "...": "..." },
  "scenarios": [
    { "id": "invoice-payment-check-001", "class": "broke",
      "baseline": { "passed": 2, "failed": 0, "errors": 0 },
      "candidate": { "passed": 0, "failed": 2, "errors": 0 },
      "failed_attempts": [{ "run": "candidate", "repeat": 1, "status": "fail", "failed_checks": ["tools_forbidden"] }] }
  ]
}
```

The full JSON schema is published at [`/schema/gate-report.json`](/schema/gate-report.json); a test keeps it in sync with the model. `version` is bumped on incompatible changes.

## In the code

- [`comparing/compare.py`](../../src/probelauf/comparing/compare.py): `compare()`, `gate()`, `metrics()`, and the `Comparison`, `ScenarioComparison`, `Outcome`, `Metrics` and `Decision` types. Both functions are pure: they take loaded runs and touch no files.
- [`comparing/report.py`](../../src/probelauf/comparing/report.py): `format_report()`, plus `format_run()`, `format_run_list()` and `format_attempt()` for `show` and `runs`
- [`comparing/formats.py`](../../src/probelauf/comparing/formats.py): `format_report_markdown()`, `format_report_json()` with the `GateReport` model, `format_run_json()` and `format_attempts_json()`
