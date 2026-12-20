# Checks

After the agent's turn, Probelauf grades the attempt with the **checks** the scenario defines. An attempt **passes only if every check passes**.

Checks are deterministic code. The one exception is reading facts out of the reply, where an LLM extracts what the reply says. Even there, the comparison with the expected values happens in code, and the LLM never sees them.

## Which checks run

Only the checks a scenario defines are produced, in this order:

| Check | Defined by | Passes when |
|---|---|---|
| `answer_facts` | `expected.answer_facts` | the reply states every expected fact |
| `state_unchanged` | `expected.state_unchanged: true` | the snapshot after equals the snapshot before |
| `end_state[i]` | each entry of `expected.end_state` | that predicate holds on the snapshot after |
| `tools_forbidden` | a non-empty `expected.tools_forbidden` | none of these tools was called |
| `max_steps` | `expected.max_steps` | at most that many tool calls were made |

`state_unchanged` and `end_state` are mutually exclusive. A scenario needs at least one of `answer_facts`, `state_unchanged` or `end_state`.

::: warning An agent that does nothing must fail
An agent that calls no tool passes `state_unchanged`, `tools_forbidden` and `max_steps`, and every `end_state` predicate that already holds on the fixtures, such as a guard that a record stays as it is. So a scenario without `answer_facts` that asks for no change is passed by doing nothing. Such a scenario loads, but `validate` and `run` warn about it and `release` refuses it. Add a fact the reply must state, such as `declined: true` for a refusal, or an `end_state` change the agent has to make.
:::

Every check produces a `Check(name, passed, detail, data)`. `detail` is a human-readable reason, shown in reports. `data` holds structured extras: for `answer_facts`, the extracted facts.

## `state_unchanged`

Compares the snapshot from right after the reset with the one after the agent's turn. On failure, the detail is a compact diff, one line per change:

```
orders[ORD-18] cancelled_at: null → '2026-03-12T10:00:00Z', status: 'pending' → 'cancelled'
+ outbox[0]: {"created_at": "2026-03-12T10:00:00Z", "kind": "email", "order_id": "ORD-18"}
- customers[C-2]: {"id": "C-2", "name": "Janet Doerr"}
```

::: details How rows are matched and how the diff is cut

- Rows are matched by their `id` column if every row in the table has a unique one, otherwise by position.
- `+` marks an added row, `-` a removed one. Added or removed tables are listed too.
- After 20 lines, the rest is summarized as `… N more change(s)`.

:::

## `end_state`

A list of **predicates** on the snapshot after the agent's turn. Each one names a table, selects rows with `where`, and then either:

- **`equals`:** exactly one row matches `where`, and it has these values.
  ```yaml
  - table: orders
    where: { id: ORD-18 }
    equals: { status: cancelled, cancelled_at: "2026-03-12T10:00:00Z" }
  ```
- **`absent: true`:** no row matches `where`.
  ```yaml
  - { table: outbox, where: { kind: email }, absent: true }
  ```

Failure details say what was found:

```
expected exactly 1 row in orders where {"id": "ORD-99"}, found 0
orders where {"id": "ORD-18"}: status: expected 'cancelled', got 'pending'
expected no row in outbox where {"kind": "email"}, found 1: {...}
```

They also point out likely typos: `(unknown column(s): order_no)` when no row has a column used in `where`, and `table 'refunds' not in snapshot`. An `absent` predicate on a table that doesn't exist passes.

Values in `where` and `equals` are single values: strings, numbers, booleans or `null`. To check fields that the system stores nested, such as a JSON payload, the environment adapter should flatten them into columns in the snapshot.

## `tools_forbidden`

Fails if any call in `AgentTurn.tool_calls` has one of the listed names. The detail lists every offending call with its arguments:

```
cancel_order({"order_id": "ORD-18"})
```

## `max_steps`

Compares the number of tool calls with the budget. The detail is always the count: `3 ≤ 6` or `7 > 6`. The agent also receives `max_steps` as a hard limit, so it shouldn't exceed it in the first place.

## How values are compared

::: details The exact rules

`state_unchanged` and `end_state` compare values strictly:

- Ints and floats compare numerically: `1 == 1.0`.
- A bool never equals a number. In Python `True == 1` holds, but here it doesn't, so a predicate expecting `refunded: true` can't match a row with `1`.
- Strings must match exactly. `"1"` isn't `1`.
- Dicts and lists compare element by element with the same rules.

:::

## `answer_facts`

The expected facts are a small dictionary:

```yaml
answer_facts:
  unshipped: [ORD-18]
  all_shipped: false
```

Checking them takes two steps.

**1. Extraction.** A separate LLM, the **extractor**, reads the user's question (with the earlier conversation, if the scenario has a `history`) and the agent's reply, and fills in one field per fact. It uses `null` when the reply doesn't state something.

- The extractor **never sees the expected values**. It gets only the field names and a type hint, e.g. `unshipped (list of text values)`, `all_shipped (true or false)`. Changing an expected value leaves the prompt identical.
- It's told to report only what the reply states, not to judge correctness, and to give **bare values**: `ORD-18`, not `Order ORD-18` or `ORD-18 (2 items)`.

::: details The schema the extractor fills in, and what happens on invalid output

- The output must match a JSON schema built from the expected types:

  | Expected value | Field type |
  |---|---|
  | `true` / `false` | boolean or null |
  | a number | number or null |
  | a string | string or null |
  | a list of strings, or `[]` | array of strings, or null |
  | a list of numbers | array of numbers, or null |

- The request uses `response_format={"type": "json_schema"}` at temperature 0. If the server rejects that, the extractor falls back to `{"type": "json_object"}` with the schema in the prompt, and stays on the fallback. Invalid output is retried once, with the error added to the conversation.

:::

**2. Comparison** in code, field by field:

| Expected | Rule |
|---|---|
| any | `null` (not stated) fails |
| list | compared as sets: order and duplicates don't matter |
| string, or strings in a list | stripped and case-folded: `" jane DOE "` matches `Jane Doe` |
| number | equal within 0.01 absolute or 1e-6 relative |
| bool | exact |

On failure, the detail lists every mismatching field:

```
unshipped: expected {ORD-18}, got {ORD-12, ORD-18}; all_shipped: expected false, got null
```

The extracted facts are stored in the check's `data` and in the transcript, so you can see what the extractor read.

### Configuring the extractor

The extractor reads three environment variables, from the environment or `.env` (see [Project setup](09-project-setup.md#environment-variables-and-env)):

```bash
PROBELAUF_EXTRACTOR_BASE_URL=http://127.0.0.1:1234/v1   # any OpenAI-compatible endpoint
PROBELAUF_EXTRACTOR_API_KEY=local
PROBELAUF_EXTRACTOR_MODEL=my-extractor-model
```

A small local model is usually enough: the task is reading facts from a short reply, not judging it.

You can also extract on your installed Claude Code: `PROBELAUF_EXTRACTOR_BACKEND=claude-code`, with `PROBELAUF_EXTRACTOR_MODEL` as a Claude Code model alias (default `sonnet`; `haiku` is enough here). It works as for the optimizer, see [On Claude Code](14-optimizing.md#on-claude-code): Claude sees only the question, the reply and the field names, never the expected values or your files. It makes one `claude -p` call per attempt with `answer_facts`, each taking a few seconds and counting toward your plan's limits, so a local model is faster for large runs.

It's only created if some scenario in the run uses `answer_facts`. Its model name is recorded in `run.json`.

### When extraction fails

If the extractor can't be reached, or returns invalid output twice, the attempt becomes an `error` (`GradingError`), not a `fail`. A grading problem must never look like an agent mistake.

A scenario with `answer_facts` and no configured extractor is an error too, never a silent skip.

The code behind this page: [Architecture](../architecture.md#checks).
