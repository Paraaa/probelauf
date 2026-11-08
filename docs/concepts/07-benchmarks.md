# 7. Benchmarks and versioning

A **benchmark** is a released, frozen set of scenarios, e.g. `v1`. Results are only compared within one benchmark. That's what keeps a comparison fair: if baseline and candidate ran on different scenarios, a change in score could come from the scenarios instead of from your change.

## Releasing

```bash
uv run probelauf release v1
```

This writes `.probelauf/benchmarks/v1.json`, the **manifest**, and pins every scenario currently in `.probelauf/scenarios/`:

```json
{
  "name": "v1",
  "created_at": "2026-03-12T09:00:00Z",
  "released_against_environment": "a1b2c3d4e5f6...",
  "scenarios": [
    { "id": "cancel-order-001", "version": 1, "sha256": "86aac631..." },
    { "id": "unshipped-orders-last-week-001", "version": 2, "sha256": "..." }
  ]
}
```

Commit the manifest. A release is **immutable**: releasing an existing name is refused, and the name `draft` is reserved.

`released_against_environment` records the environment version at release time, for reference only. It's never enforced: you can run `v1` against a newer environment, and that's exactly how you test an environment change.

## How a benchmark stays frozen

There's no copy of the scenarios inside the manifest. It pins each scenario by **id, version and content hash**. When a benchmark is loaded, every scenario must still match:

| Situation | Result |
|---|---|
| Scenario unchanged | loads |
| Only comments, key order or formatting changed in the YAML | loads: the hash is over the parsed content, not the file |
| A field left at its default is written out explicitly, or removed | loads: defaults don't count |
| Content changed, same `version` | error: *content changed without a version bump* |
| `version` bumped | error: *version bumped — release a new benchmark* |
| Scenario file missing | error, naming any scenario files that couldn't be read |
| New scenario that isn't in the manifest | ignored |
| Broken scenario file that isn't in the manifest | ignored, so a half-written draft doesn't block released benchmarks |

## Changing a scenario

Released scenarios are never edited in place. To change one:

1. Edit it and **bump its `version`**.
2. **Release a new benchmark**, e.g. `v2`.
3. **Re-run your current production config on `v2`** to get a new baseline.

After the bump, `v1` can no longer be loaded. `probelauf validate` reports it as a warning, not an error: retiring old releases this way is normal. The `id` stays the same across versions, so you can still follow one scenario over time.

## The three axes of a run

Every run records three independent things:

| Axis | Recorded as | Changes when |
|---|---|---|
| **Benchmark** | `benchmark`: name or `draft` | you release a new set of scenarios |
| **Agent config** | `config.name` and `config.sha256` | you change the prompt, model, temperature, … |
| **Environment** | `environment_version` | you change the system's code: server, tools, tool descriptions |

`compare` requires the **same benchmark** and reports which of the other two axes changed. That gives you two kinds of experiments on one benchmark:

- **Config change:** same environment, new config. "Does the new prompt help?"
- **Environment change:** same config, new environment version. "Did rewriting the tool descriptions in the server break anything?"

If both changed, the comparison warns that flips can't be attributed to either.

Keep the axes apart in your adapter too: compute the environment version from the code that runs only, not from `.probelauf/`, tests or docs, so committing a benchmark or fixing a README doesn't count as an environment change.

## Draft runs

A run without `--benchmark` runs the current scenarios and is recorded as benchmark `draft`. Use draft runs while writing scenarios. They can't be compared, because the scenarios behind them may have changed in between.

## In the code

[`store.py`](../../src/probelauf/store.py): `release()`, `load_manifest()`, `load_benchmark()`, `list_benchmarks()`, and the `Manifest` and `ScenarioRef` models. The content hash is `content_hash()` in [`scenario.py`](../../src/probelauf/scenario.py).
