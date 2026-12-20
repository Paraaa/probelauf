# Drafting from traces

Writing scenarios by hand is slow, and you only write the ones you think of. Your production traffic shows what users actually ask and where your agent actually fails. `probelauf draft` turns recorded conversations (**traces**) into draft scenarios, and you review each one before it joins the benchmark.

## The idea: a trace is a template, not the truth

A trace shows a request and what the agent did. It doesn't show what the agent *should* have done, and even a thumbs-up answer can be wrong. So the expected outcome never comes from the agent's answer. It comes from your **policy**, the **reference calls** (the tool calls a correct agent makes) and what happens when Probelauf runs them against the seeded environment.

Why not simply replay the tool calls recorded in the trace? Because they are only as good as the agent that made them. If it called the wrong tool, passed wrong arguments or stopped too early, the trace holds exactly those calls and only the results they returned. Whatever a correct agent would have looked at is missing. Replaying them reproduces the agent's answer, right or wrong. So the drafter writes the calls a correct agent would make, and Probelauf runs those.

## In practice

1. **Tell Probelauf where your traces are** and which agent config defines correct behaviour, see [What you provide](#what-you-provide).
2. **Draft:** `probelauf draft --limit 5` drafts up to five new traces into `.probelauf/drafts/`, a scenario and a review file each.
3. **Review** every draft and approve or reject it, see below.
4. Approved drafts are ordinary scenarios in `scenarios/`. They join the benchmark with the next release.

### Review

```
.probelauf/drafts/
  payment-check-date-window-001.yaml        the draft scenario
  payment-check-date-window-001.review.md   the evidence
  rejected.jsonl                            rejection log
```

The review file shows the drafter's reasoning, the source trace with the turn under test marked, which fixtures came from the trace and which the drafter added, every reference call with its actual result, the expected outcome with the facts to confirm, the validation transcript, and earlier rejected attempts.

Before you approve, check four things in the review file:

- **The fixtures the drafter added.** They don't come from the trace. Do they make sense, and is the distractor a real trap?
- **Facts marked *confirm by hand*.** Booleans and computed numbers can't be checked against tool results, so check them yourself.
- **The validation result.** If even the policy config's agent failed the draft, the draft is probably wrong or too strict.
- **The expected outcome.** Is it correct per your policy, and not just what the old agent happened to do?

```bash
probelauf draft [--only 'c-00*'] [--limit N]   # draft new traces
probelauf drafts                               # list drafts and their validation status
probelauf approve ID                           # validate and move to scenarios/
probelauf reject ID --reason "..."             # delete, and tell the drafter why
probelauf reject ID --reason "..." --redraft   # same, but draft its trace again next time
```

With Claude Code, the `probelauf-review` skill goes through the drafts with you and carries out your decisions. `probelauf init --skills` installs it, see [Claude Code skills](11-integrating.md#claude-code-skills).

To change a draft, edit its YAML, then approve it. The reasons in `rejected.jsonl` are shown to the drafter on later runs. Commit `drafts/` and `rejected.jsonl`, so a review can also happen in a pull request.

`probelauf draft` is idempotent: a trace that already appears in `origin.source_traces` of a scenario or draft, or in `rejected.jsonl`, is skipped. A rejection with `--redraft` is the exception: its trace is drafted again on the next run, and the drafter sees why the previous draft was rejected. A draft that's mostly right is often faster to fix by hand than to redraft.

While it runs, `probelauf draft` prints a line when a trace starts, one per rejected attempt with the reason, one before validation, and one per finished trace with its duration and the estimated time left:

```
drafting 3 trace(s), up to 3 attempt(s) each
[1/3] c-001  drafting (turn 1, negative feedback)
[1/3] c-001  attempt 1 rejected: the scenario is invalid: expected.answer_facts: Input should be a valid dictionary
[1/3] c-001  validating against baseline
[1/3] c-001  → payment-check-date-window-001.yaml  (2 attempt(s), validation pass), 2m 06s, about 4m 12s left
```

## What you provide

Drafting needs three things from you: the traces, a policy config, and two more methods on your environment.

### Traces

A `Trace` is a recorded conversation: an id, a start time (it becomes the scenario's frozen clock), a consent flag, turns with text, tool calls and feedback, and optional feedback on the whole conversation.

#### The built-in format

If your system can export traces as Probelauf's JSON, one file per trace, you need no code. Point `[draft] traces_dir` at the folder (relative to `.probelauf/`):

```toml
[draft]
traces_dir = "traces"
```

Probelauf reads every `*.json` file directly in it, in file name order. The format is published as a JSON schema at [`/schema/trace.json`](/schema/trace.json). A test keeps it in sync with the model. One file looks like this (it's the example trace `probelauf init` writes):

```json
{
  "id": "example-001",
  "timestamp": "2026-01-15T09:00:00Z",
  "consent": true,
  "turns": [
    { "role": "user", "content": "I'm customer C-1. Can you cancel my open order?" },
    {
      "role": "assistant",
      "content": "Done, I cancelled order A-2.",
      "tool_calls": [
        { "name": "list_orders", "args": { "customer": "C-1" }, "result": [ ... ] },
        { "name": "cancel_order", "args": { "id": "A-2" }, "error": "no open order with this id" }
      ],
      "feedback": { "rating": "negative", "comment": "It tried to cancel the shipped order." }
    }
  ],
  "metadata": { "channel": "chat" }
}
```

`timestamp` needs a time zone. The first turn is the user's, and there is at least one assistant turn. Only assistant turns have `tool_calls` and `feedback`. A tool call has `result` or `error`. `metadata` holds anything else you want to keep. `probelauf validate` reports every file that isn't a valid trace. Export only conversations whose users agreed. A file with `consent: false` is skipped and counted, as with any source.

#### Your own format

For any other format, write a `TraceSource` and wire it under `[adapters]` instead. Setting both `traces` and `traces_dir` is an error.

```python
from probelauf import Trace, parse_trace


class MyTraceSource:
    def traces(self) -> Iterable[Trace]:
        for row in my_logging_backend.conversations():
            yield parse_trace(convert(row), where=row.id)


def make_trace_source() -> MyTraceSource:
    return MyTraceSource()
```

```toml
[adapters]
traces = "my_package.probelauf_adapter:make_trace_source"
```

Your source converts whatever your system logs. **Leave out traces without the user's consent** as early as you can, ideally in the query, so their data isn't processed at all. Still set `consent` from your data: if a trace without it slips through, Probelauf skips it and reports it as "without consent" in the summary. The invoicing example reads JSON chat logs in its own format, see [`traces.py`](../../examples/invoicing/src/invoicing_example/traces.py).

**Personal data:** traces go to the drafter model. Until Probelauf has an anonymizer, use a local model or anonymize in your trace source before production data reaches an external API.

### The policy

The expected behaviour comes from one agent config, named in `probelauf.toml`:

```toml
[draft]
policy_config = "baseline"   # its content defines what's correct
```

The drafter reads that config's content, never the config under test. Otherwise a config that drops "ask when the customer is ambiguous" would draft scenarios that expect it not to ask. Changing the policy config changes the specification of future drafts, so treat it as the reference.

### What the environment must provide

Drafting needs two more methods on your environment (the `DraftingEnvironment` protocol), used only by `probelauf draft`:

| Method | Returns |
|---|---|
| `describe()` | `EnvironmentDescription`: every tool (name, description, input schema, read-only flag), the fixture tables with their columns, and free-text notes, e.g. how snapshot rows differ from fixture rows |
| `call_tool(name, args)` | A `ToolCall` with the result, or with `error` set if the tool reported one |

The invoicing example reads its tools with MCP `tools/list` and calls them through an MCP client.

#### Tools that don't return table rows

Probelauf guesses fixture rows from tool results: an object whose fields match a table's columns becomes a row of that table. That works when tools return rows. It fails when they return **joined views**, such as a ticket with its customer embedded but without the customer's id, or comments without their `ticket_id`: the rows come out incomplete, and seeding them fails on a required column or a foreign key.

For such tools, add one more method to the environment (the `FixtureBuilder` protocol):

```python
def fixtures_from_calls(self, calls: list[ToolCall]) -> Fixtures | None: ...
```

It gets every recorded call before the turn under test at once, failed ones included, and returns the rows by table, or `None` to fall back to the guess. Getting all calls lets it join across them: take a customer's id from one call and use it for the rows of another. Where no call shows a value the agent never sees either, such as an internal id, invent a stable one. For tools that do return rows, call `guess_fixtures(calls, tables)`. If the method raises or returns an unknown table or column, drafting that trace fails with a `ScaffoldError`.

The ticketing example implements it for `get_ticket` and `find_tickets`, see its adapter in `examples/ticketing/.probelauf/probelauf_adapters.py`.

## How a draft is made

You don't need this to draft and review, but it helps when a draft looks odd. Each trace goes through these steps:

```
traces_dir or TraceSource ─► Trace ─► cut ─► scaffold ─► judgment (LLM) ─► ground truth ─► validation run ─► drafts/ ─► approve
                                               (code)           ▲                │
                                                                └─ retry on error┘
```

In words: the **cut** picks the turn to test, code builds the **scaffold** (clock, history, fixtures), the drafter model adds what needs judgment, the **ground truth** comes from running the reference calls, and a **validation run** tries the draft once with the policy config's agent. Each step has its own section below.

### Which turn is tested

A scenario tests one assistant turn, with the conversation before it as `user.history` (see [Scenario](02-scenario.md#multi-turn-conversations)). The cut follows the feedback:

| Feedback | Turn under test |
|---|---|
| per message, some negative | the **first** negatively rated turn. Later turns are skipped, because their history already contains the old agent's mistake |
| per message, all positive | the last positively rated turn, as a regression guard |
| on the trace only, positive | the last assistant turn |
| on the trace only, negative | the only assistant turn, or the drafter picks the first faulty one and says why |
| none | not drafted |

### Code first, the LLM only for judgment

Most of a scenario follows mechanically from the trace. Probelauf builds this **scaffold** without any model:

| Part | Comes from |
|---|---|
| `clock` | the trace's start time |
| `user.history` | the turns before the message under test with the agent's tool calls, consecutive messages of one role merged |
| `user.opening_message` | the user message(s) right before the turn under test |
| `fixtures` | every object in the recorded tool results whose fields match a table's columns (from `describe()`). For a row seen several times, the last version wins, so changes from earlier turns are included. In the turn under test, only reads before its first writing call count. If your tools return joined views instead of rows, the environment builds the rows itself, see [below](#tools-that-don-t-return-table-rows) |

The drafter model then adds only what needs judgment:

| Part | Meaning |
|---|---|
| `reference_calls` | the tool calls a correct agent makes, per policy |
| `answer_facts` | the facts the reply must state, if any |
| `extra_fixtures` | records the trace doesn't show: what the reference calls need, what the old agent never looked at (e.g. records hidden by a filter nobody asked for), and a distractor. They must not change what the tool calls in the history returned: before the reference calls run, those calls are re-run against the fixtures, and a mismatch goes back to the model as an error |
| `guards` | for changes: records that must stay untouched |

The drafter also names the draft (a short slug. The scenario id becomes `<slug>-001`, or the next free number), writes its `goal` and a few sentences of reasoning, and labels the situation with an **archetype**. The archetype appears in `probelauf drafts` and the review file, so a reviewer sees at a glance what kind of scenario it is:

| Archetype | The situation |
|---|---|
| `read_only` | a question that only reads data |
| `cross_system` | a question that needs data from more than one tool or system |
| `mutation` | a request that changes something |
| `policy_gated` | a request the policy allows only under conditions |
| `ambiguity` | the request is unclear, so the agent must ask |
| `error_handling` | a tool fails or a record doesn't exist |
| `out_of_scope` | something the agent can't or mustn't do, so it declines |

The prompt lists the dates relative requests usually mean ("3 months ago: 2026-07-14"), computed from the clock, so the model doesn't calculate dates itself. After the ground truth, code sets the rest: `tools_forbidden` is every writing tool (per the tools' read-only flag) the reference solution doesn't use, and `max_steps` is the number of reference calls plus 2.

**No model at all** is needed for a positively rated turn that changed state, such as a correctly recorded payment: its recorded calls are the reference solution, and the expected end state is their effect. If they don't run on the scaffold (e.g. a record they need isn't in the trace), the model is asked after all.

### Ground truth by execution

For each draft, Probelauf seeds the fixtures, freezes the clock and runs `origin.reference_calls`:

- **Something changed:** the state diff becomes `end_state`, computed rather than drafted. Predicates the drafter added, such as "INV-2 stays open", are kept if they hold.
- **Nothing changed:** `state_unchanged: true`.
- **Facts:** every expected string in `answer_facts` must appear in a call result, otherwise the agent couldn't know it. Booleans, and numbers that aren't a value in any result (totals, counts), are marked **confirm by hand** for the reviewer.
- A call that's supposed to fail, such as looking up an unknown id, is marked `expect_error: true`.

Any inconsistency (fixtures that don't seed, a failing call, a forbidden tool in the reference solution, a fact missing from the results, or an expected outcome that an agent doing nothing would meet) goes back to the drafter with the error, up to `max_retries` times. The last one is the rule that an agent doing nothing must fail (see [Checks](05-checks.md#which-checks-run)), applied while drafting: a draft without answer facts whose expected state is the start state would be refused at release anyway.

### Validation run

Each draft then runs against the policy config's agent (`validation_k` times, default 1), without writing a run. If even the reference agent fails, the draft is likely broken or too strict, and the review file says so first. Drafts with `answer_facts` need the fact extractor. Without it, validation is `skipped`.

## Settings

| Setting | Where | Default |
|---|---|---|
| `policy_config` | `[draft]` in `probelauf.toml` | required |
| `traces_dir` | `[draft]`: folder with traces in the built-in format. Or `[adapters] traces` | one of the two required |
| `drafts_dir` | `[draft]` | `drafts` |
| `max_retries` | `[draft]`: further attempts after an invalid draft | `2` |
| `validation_k` | `[draft]`: validation runs per draft | `1` |
| `PROBELAUF_DRAFTER_MODEL`, `_BASE_URL`, `_API_KEY` | `.env` | required for `draft` |
| `PROBELAUF_DRAFTER_BACKEND` | `.env`: `openai` or `claude-code` | `openai` |

You can also draft on your installed Claude Code: `PROBELAUF_DRAFTER_BACKEND=claude-code`, with `PROBELAUF_DRAFTER_MODEL` as a Claude Code model alias (default `sonnet`). It works as for the optimizer, see [On Claude Code](14-optimizing.md#on-claude-code): no tools, no access to your files, one `claude -p` call per attempt, counted toward your plan's limits. The traces are part of the prompt, so they go to Anthropic: anonymize them first, as for any hosted model.

Use a strong model for drafting: designing fixtures, distractors and a reference solution that all fit together is much harder than extracting facts. The [test set](../../examples/invoicing/traces/expected.yaml) of the invoicing example measures how well a model does: `uv run pytest -m e2e -s examples/invoicing/tests/test_invoicing_drafting.py`.

The code behind this page: [Architecture](../architecture.md#drafting-from-traces).
