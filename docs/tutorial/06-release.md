# 6. Release a benchmark

::: warning Draft
The output below is illustrative.
:::

So far, every run went over whatever is in `scenarios/` right now. That's fine while you write scenarios, but useless for comparing: if you change a scenario between two runs, a different score could come from the scenario instead of from your agent. Before you compare anything, you freeze the scenarios.

## Release

```bash
uv run probelauf validate
uv run probelauf release v1
```

```
released v1: 5 scenario(s), environment 3f2a9c1 → .probelauf/benchmarks/v1.json
```

Open `.probelauf/benchmarks/v1.json`. It's a **manifest**: no copy of the scenarios, just each one's id, version and content hash, plus the environment version it was released against.

```json
{
  "name": "v1",
  "created_at": "2026-11-29T10:45:00Z",
  "released_against_environment": "3f2a9c1...",
  "scenarios": [
    { "id": "mark-paid-001", "version": 1, "sha256": "86aac631..." },
    { "id": "payment-check-distractor-001", "version": 1, "sha256": "..." }
  ]
}
```

A release is **immutable**. Releasing `v1` again is refused. Scenarios belong in version control like code: if your project is a git repository, commit `.probelauf/` now (without `runs/`, which `init` already ignores).

Now run the benchmark, with `-b`:

```bash
uv run probelauf run -c baseline -b v1 -k 3
```

This run is `baseline@v1`, the reference everything else is compared against in the next chapter.

## What happens when you change a scenario

Edit `mark-paid-001.yaml`: add a comment, and reorder two keys. Then:

```bash
uv run probelauf validate
```

Nothing happens. The hash is over the parsed content, not the file, so formatting doesn't count. Now change something real, such as `max_steps: 4` to `max_steps: 5`:

```bash
uv run probelauf validate
```

```
warning: benchmark v1: mark-paid-001: content changed without a version bump
```

Bump `version: 1` to `version: 2`, and the warning becomes *version bumped — release a new benchmark*. That's the rule: a released scenario is never edited in place. You bump its version, release `v2`, and run your baseline on `v2` again. Results on `v1` and `v2` are never compared with each other. [Benchmarks and versioning](../concepts/07-benchmarks.md) explains why `v1` then stops loading.

Undo the change, so `v1` loads again.

**Next:** [check a change against the benchmark](07-check-a-change.md).
