# 11 — Compare and gate

**Goal:** Tell per scenario what a change broke or fixed, and turn that into a gate decision.

**Depends on:** 09

## Scope

`src/probelauf/compare.py` and `src/probelauf/report.py`.

### Comparison

`compare(run_a, run_b) -> Comparison`

- **Same benchmark required.** Different benchmarks, or either run being `draft`, makes the comparison `invalid`.
- **Axes:** report whether `config` (name or sha256) and `environment_version` differ. If both differ, add a warning: "both config and environment changed — flips can't be attributed".
- Per scenario, ignoring `env_error` and `harness_error` results:

  | Class | Baseline | Candidate |
  |---|---|---|
  | `broke` | all pass | all fail |
  | `fixed` | all fail | all pass |
  | `stable_pass` / `stable_fail` | unchanged | unchanged |
  | `noise` | any other mix | any other mix |

  A scenario with no valid results on either side gets the class `missing`.
- Metrics per run:
  - **success rate:** passed results / valid results
  - **pass^k:** scenarios that passed all repeats / scenarios
  - **error count**
- `k` may differ between the two runs.

### Gate

`gate(comparison) -> Decision(code, reasons)`

| Code | When |
|---|---|
| `3` invalid | comparison invalid, or more than 10% of the candidate's results are errors, or any scenario is `missing` |
| `2` block | any candidate result failed `tools_forbidden` |
| `1` review | any scenario is `broke` |
| `0` pass | otherwise |

The first matching rule from the top wins.

### Report

Terminal output:
- header: both run ids and the axis changes
- metrics side by side
- broke and fixed lists, with the failing check details from one candidate repeat
- noise count
- the decision with its reasons

## Out of scope

Noise band and aggregate-drop gating, category breakdowns, Markdown or HTML output.

## Done when

Tests with constructed runs cover:
- each classification
- each gate rule and its precedence
- the axis detection and the both-changed warning
- different `k` on each side
- errors excluded from classification
