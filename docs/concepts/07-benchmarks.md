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

Commit the manifest. A release is **immutable**: releasing an existing name is refused, and the name `draft` is reserved. A release is also refused while a scenario would pass for an agent that does nothing (see [Checks](05-checks.md#which-checks-run)): fix those first, `validate` lists them.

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

::: warning Why `v1` stops loading
Retiring `v1` is a deliberate design choice. A benchmark should always measure the system as it is now. Outdated scenarios describe behaviour the current system no longer has, so running them yields insights that no longer hold. Probelauf could keep old scenario versions around, but it doesn't, for three reasons:

- **A bumped scenario replaces an outdated one.** You change a released scenario because it no longer describes correct behaviour: the policy changed, the expected state was wrong, or the system now works differently. A run on `v1` would measure your agent against a standard you've already rejected. A pass there means nothing, and a fail may not be a regression.
- **Old results don't carry over anyway.** Results are only compared within one benchmark, so a `v1` baseline can't be compared with a `v2` candidate. When a scenario changes, you need a fresh baseline on `v2` regardless; keeping `v1` alive wouldn't save that run.
- **One version per scenario keeps the project simple.** A manifest pins scenarios by hash but holds no copy of them; `.probelauf/scenarios/` holds exactly one version of each. Keeping `v1` loadable would mean archiving every old version next to the current one, and every run would have to pick the right copy. Agents, prompts and environments change fast, so old versions would pile up while being run less and less.

Nothing is lost: the `v1` manifest stays committed, its runs stay in `.probelauf/runs/`, and git history has the scenario files as they were at release. To reproduce an old result, check out that commit.
:::

## The three axes of a run

A score changes for one of three reasons: the scenarios changed, the agent changed, or the system it works against changed. To tell which, every run records all three as separate **axes**:

| Axis | Recorded as | Changes when | Examples |
|---|---|---|---|
| **Benchmark** | `benchmark`: release name or `draft` | you release a new set of scenarios | `v1` → `v2` after bumping a scenario |
| **Agent config** | `config.name` and `config.sha256` | you edit or switch the agent config | new system prompt, other model, different temperature |
| **Environment** | `environment_version` | you change the code of the system under test | server logic, tool signatures, tool descriptions |

The axes are independent: changing one says nothing about the others. A new prompt doesn't change the environment version, and a new server release doesn't change the config hash.

### What `compare` checks

- **The benchmark must be the same.** It's the measuring stick. Runs on different benchmarks, or on `draft`, measure different things, so `compare` refuses them with an error.
- **The other two axes may differ, and the report names which did.** That's what tells you what the comparison is about.

That gives you these experiments on one benchmark:

| Config | Environment | Experiment | Question it answers |
|---|---|---|---|
| changed | same | **config change** | *Does the new prompt or model help interacting with the system?* |
| same | changed | **environment change** | *Did rewriting the tool descriptions break anything?* |
| same | same | **rerun** | *How consistent is the agent on its own?* |
| changed | changed | **mixed change** | Valid, but `compare` warns. Avoid it: you can't tell whether a changed result comes from the new config or from the environment change. |

A rerun is a calibration check. Since nothing changed between the two runs, every difference is random. If scenarios still come out as `broke` or `fixed`, a single comparison can't be trusted at this k. Increase k to reduce the noise and randomness in the result.

Change one axis at a time. If you have to change both, compare in two steps: config first on the old environment, then the environment with the new config.

### Keeping the axes apart in your adapter

The axes only help if each one changes for its own reason. A config's hash comes from its content, so that part is automatic. The environment version is up to your adapter: compute it from the code that runs, not from the whole repository. Leave out `.probelauf/` (scenarios, configs and benchmarks are axes of their own), tests and docs (they don't change behaviour). Otherwise, committing a benchmark or fixing a README would look like an environment change, and every comparison after it would report one that didn't happen. See [the version](03-environment.md#the-version) for how the invoicing example does it.

## Draft runs

A run without `--benchmark` runs the current scenarios and is recorded as benchmark `draft`. Use draft runs while writing scenarios. They can't be compared, because the scenarios behind them may have changed in between.

## In the code

[`project/store.py`](../../src/probelauf/project/store.py): `release()`, `load_manifest()`, `load_benchmark()`, `list_benchmarks()`, and the `Manifest` and `ScenarioRef` models. The content hash is `content_hash()` in [`core/scenario.py`](../../src/probelauf/core/scenario.py).
