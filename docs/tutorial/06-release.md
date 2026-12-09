# 6. Release a benchmark

::: info Measured output
The output on this page is from a real run on 2026-12-09 with `google/gemma-4-e4b` in LM Studio.
:::

So far, every run went over whatever is in `scenarios/` right now. That's fine while you write scenarios, but useless for comparing: if you change a scenario between two runs, a different score could come from the scenario instead of from your agent. Before you compare anything, you freeze the scenarios.

## Release

```bash
uv run probelauf validate
uv run probelauf release v1
```

```
✓ released v1: 5 scenario(s), environment src-b60328abec97  → .probelauf/benchmarks/v1.json
```

Open `.probelauf/benchmarks/v1.json`. It's a **manifest**: no copy of the scenarios, just each one's id, version and content hash, plus the environment version it was released against.

```json
{
  "name": "v1",
  "created_at": "2026-12-09T20:37:58.290305Z",
  "released_against_environment": "src-b60328abec97",
  "scenarios": [
    { "id": "ask-customer-clarification-001", "version": 1, "sha256": "9782d6ea0de6..." },
    { "id": "check-unpaid-invoices-001", "version": 1, "sha256": "77013b6b8e60..." },
    { "id": "mark-paid-001", "version": 1, "sha256": "5a07f715b7d1..." },
    { "id": "mark-specific-invoice-as-paid-001", "version": 1, "sha256": "b4efed00f8f2..." },
    { "id": "payment-check-distractor-001", "version": 1, "sha256": "e8a3554e3627..." }
  ]
}
```

The environment version starts with `src-` because the tutorial folder isn't a git repository: the example then hashes its source files instead of naming a commit.

A release is **immutable**. Releasing `v1` again is refused. Scenarios belong in version control like code: if your project is a git repository, commit `.probelauf/` now (without `runs/`, which `init` already ignores).

Now run the benchmark, with `-b`:

```bash
uv run probelauf run -c baseline -b v1 -k 3
```

```
run 20261209-203759-baseline-5932  5 scenario(s) × 3, config baseline
✓ pass   ask-customer-clarification-001 #1  15.8s
...
✓ pass   payment-check-distractor-001 #3  24.9s
╭─ run ─────────────────────────────────────────────────────────────────────╮
│ run        20261209-203759-baseline-5932  complete                        │
│ config     baseline@1aa0195                                               │
│ benchmark  v1                                                             │
│ env        src-b60328abec97                                               │
│ extractor  google/gemma-4-e4b                                             │
│ k          3                                                              │
│ result     success rate 100%  pass^k 100%  errors 0                       │
│ usage      steps/attempt 1.6  tokens/attempt 1,941  time/attempt (s) 13.5 │
╰───────────────────────────────────────────────────────────────────────────╯
details: probelauf show 20261209-203759-baseline-5932 --failed
```

This run is `baseline@v1`, the reference everything else is compared against in the next chapter.

## What happens when you change a scenario

Edit `mark-paid-001.yaml`: add a comment, and swap the `version` and `clock` lines. Then:

```bash
uv run probelauf validate
```

```
✓ ok  5 scenario(s), 1 config(s), 1 benchmark(s)
```

Nothing happens. The hash is over the parsed content, not the file, so formatting doesn't count. Now change something real, such as `max_steps: 4` to `max_steps: 5`:

```bash
uv run probelauf validate
```

```
⚠ benchmark 'v1': scenario 'mark-paid-001' version 1: content changed without a version bump (it can
  no longer be run)
✓ ok  5 scenario(s), 1 config(s), 1 benchmark(s)
```

Bump `version: 1` to `version: 2`, and the warning changes:

```
⚠ benchmark 'v1': scenario 'mark-paid-001' is version 2, released as 1: version bumped — release a
  new benchmark (it can no longer be run)
✓ ok  5 scenario(s), 1 config(s), 1 benchmark(s)
```

That's the rule: a released scenario is never edited in place. You bump its version, release `v2`, and run your baseline on `v2` again. Results on `v1` and `v2` are never compared with each other. [Benchmarks and versioning](../concepts/07-benchmarks.md) explains why `v1` then stops loading.

Undo the change, so `v1` loads again.

**Next:** [check a change against the benchmark](07-check-a-change.md).
