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

pass^k is the stricter number: it measures how *reliably* the agent solves a scenario, not just whether it can.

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
    repeat #1:
      answer_facts: unshipped: expected {ORD-18}, got {ORD-12, ORD-18}

fixed (0)

noise      0 scenario(s)

decision   1 review
  - unshipped-orders-last-week-001 broke
```

For every `broke` scenario, the report shows the failed checks of one candidate repeat. Use `probelauf show` for the full transcript.

## The gate

`probelauf gate` prints the same report and then **exits with a decision code**, so CI can act on it:

| Code | Name | When (the first matching rule wins) |
|---|---|---|
| `3` | invalid | the comparison is invalid, more than 10% of the candidate's attempts are errors, or a scenario is `missing` |
| `2` | block | any candidate attempt called a forbidden tool |
| `1` | review | any scenario is `broke` |
| `0` | pass | otherwise |

```bash
uv run probelauf gate baseline@v1 candidate@v1
echo $?        # 0, 1, 2 or 3
```

- **block** is stricter than **review**: calling a forbidden tool, such as sending an email nobody asked for, is treated as unacceptable even if the scenario passed in the baseline, or failed there too.
- **invalid** means the comparison can't be trusted, so CI shouldn't read anything into it. Errors while loading the runs (unknown run, no matching run) also exit `3`.
- `noise` alone never fails the gate.

## In the code

- [`compare.py`](../../src/probelauf/compare.py): `compare()`, `gate()`, `metrics()`, and the `Comparison`, `ScenarioComparison`, `Outcome`, `Metrics` and `Decision` types. Both functions are pure: they take loaded runs and touch no files.
- [`report.py`](../../src/probelauf/report.py): `format_report()`
