# Drafting from traces

`probelauf draft` turns recorded conversations (**traces**) into draft scenarios, so your benchmark covers what users really ask and where your agent really fails. You review each draft before it joins the benchmark.

## The idea: a trace is a template, not the truth

A trace shows a request and what the agent did, not what it *should* have done. Even an answer with a thumbs-up can be wrong, as [the tutorial shows](../tutorial/05-drafting.md). Replaying the recorded tool calls would only reproduce that answer, right or wrong. So the drafter writes the **reference calls**, the tool calls a correct agent makes according to your **policy**. Probelauf runs them against the seeded environment, and what they return and change is the expected outcome.

## In practice

1. **Set up** your traces, the policy config and the environment, see [What you provide](#what-you-provide).
2. **Draft:** `probelauf draft` writes a scenario and a review file per trace into `.probelauf/drafts/`.
3. **Review** every draft, and approve or reject it.
4. **Release:** approved drafts are ordinary scenarios in `scenarios/` and join the benchmark with the next release.

```bash
probelauf draft [--only 'c-00*'] [--limit N]   # draft new traces
probelauf drafts                               # list drafts and their validation status
probelauf approve ID                           # validate and move to scenarios/
probelauf reject ID --reason "..."             # delete, and tell the drafter why
probelauf reject ID --reason "..." --redraft   # same, but draft its trace again next time
```

`draft` skips every trace that already led to a scenario, a draft or a rejection, so you can run it again whenever new traces arrive. Only a rejection with `--redraft` puts a trace back in line.

### Review

Next to each draft `<id>.yaml` is `<id>.review.md` with the evidence: the drafter's reasoning, the trace, every reference call with its result, and the validation run. Check four things in it before you approve:

- **The fixtures the drafter added.** They don't come from the trace. Do they make sense, and is the distractor a real trap?
- **Facts marked *confirm by hand*.** Booleans and computed numbers can't be checked against tool results, so check them yourself.
- **The validation result.** If even the policy config's agent failed the draft, the draft is probably wrong or too strict.
- **The expected outcome.** Is it correct per your policy, and not just what the old agent happened to do?

To change a draft, edit its YAML, then approve it. For a draft that's mostly right, that's often faster than drafting it again. The reasons for rejections are kept in `drafts/rejected.jsonl` and shown to the drafter on later runs. Commit the `drafts/` folder, so a review can also happen in a pull request.

With Claude Code, the `probelauf-review` skill goes through the drafts with you and carries out your decisions, see [Claude Code skills](11-integrating.md#claude-code-skills).

## What you provide

Drafting needs three things from you: the traces, a policy config, and two more methods on your environment.

### Traces

A trace is a recorded conversation: an id, a start time (it becomes the scenario's frozen clock), a consent flag, and turns with text, tool calls and feedback. There can also be feedback on the whole conversation. Traces without any feedback are skipped.

::: warning Personal data
Traces go to the drafter model, by default to Anthropic through Claude Code. Probelauf has no anonymizer, so anonymize them before they reach a hosted model, or use a local one. Export only conversations whose users agreed. Probelauf skips and counts any trace with `consent: false`.
:::

#### The built-in format

If your system can export traces as Probelauf's JSON, you need no code. Point `traces_dir` at the folder, relative to `.probelauf/`:

```toml
[draft]
traces_dir = "traces"
```

Probelauf reads every `*.json` file directly in it, one trace per file. The full format is a [JSON schema](/schema/trace.json). One file looks like this:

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

- `timestamp` needs a time zone.
- The first turn is the user's, and there is at least one assistant turn.
- Only assistant turns have `tool_calls` and `feedback`. A tool call has `result` or `error`.
- `metadata` holds anything else you want to keep.

`probelauf validate` reports every file that isn't a valid trace.

#### Your own format

For any other format, write a `TraceSource` and name it under `[adapters]`, instead of `traces_dir`. Setting both is an error.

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

**Leave out traces without the user's consent** as early as you can, ideally in the query, so their data isn't processed at all. Still set `consent` from your data, as a second safeguard. For a complete source, see the invoicing example's [`traces.py`](../../examples/invoicing/src/invoicing_example/traces.py).

### The policy

The expected behaviour comes from one agent config, named in `probelauf.toml`:

```toml
[draft]
policy_config = "baseline"   # its content defines what's correct
```

The drafter reads only this config, never the one under test. Otherwise a worse prompt would draft scenarios that expect the worse behaviour. Changing the policy config changes what future drafts expect, so treat it as the reference.

### What the environment must provide

Two more methods on your environment (the `DraftingEnvironment` protocol):

| Method | Returns |
|---|---|
| `describe()` | `EnvironmentDescription`: every tool (name, description, input schema, read-only flag), the fixture tables with their columns, and free-text notes, e.g. how snapshot rows differ from fixture rows |
| `call_tool(name, args)` | A `ToolCall` with the result, or with `error` set if the tool reported one |

The invoicing example reads its tools with MCP `tools/list` and calls them through an MCP client.

#### Tools that don't return table rows

Probelauf guesses fixture rows from tool results: an object whose fields match a table's columns becomes a row of that table. That fails when tools return **joined views**, such as a ticket with its customer embedded but without the customer's id. The rows come out incomplete and can't be seeded.

For such tools, add one more method to the environment (the `FixtureBuilder` protocol):

```python
def fixtures_from_calls(self, calls: list[ToolCall]) -> Fixtures | None: ...
```

It gets every recorded call before the turn under test at once, failed ones included, and returns the rows by table, or `None` to fall back to the guess.

- **Join across calls:** take a customer's id from one call and use it for the rows of another.
- **Invent a stable value** where no call shows one, such as an internal id. The agent never saw it either.
- **Tools that do return rows:** call `guess_fixtures(calls, tables)` for them.

If the method raises or returns an unknown table or column, drafting that trace fails with a `ScaffoldError`. The ticketing example implements it for `get_ticket` and `find_tickets`, see its adapter in `examples/ticketing/.probelauf/probelauf_adapters.py`.

## How a draft is made

You don't need this to draft and review, but it helps when a draft looks odd. Each trace goes through these steps:

```
traces_dir or TraceSource ─► Trace ─► cut ─► scaffold ─► judgment (LLM) ─► ground truth ─► validation run ─► drafts/ ─► approve
                                               (code)           ▲                │
                                                                └─ retry on error┘
```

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
| `user.history` | the turns before the message under test, with the agent's tool calls |
| `user.opening_message` | the user message(s) right before the turn under test |
| `fixtures` | the rows found in the recorded tool results, or built by [your environment](#tools-that-don-t-return-table-rows) |

For a row seen several times, the last version wins, so changes from earlier turns are included. In the turn under test, only reads before its first writing call count.

The drafter model then adds what needs judgment:

| Part | Meaning |
|---|---|
| `reference_calls` | the tool calls a correct agent makes, per policy |
| `answer_facts` | the facts the reply must state, if any |
| `extra_fixtures` | records the trace doesn't show: what the reference calls need, what the old agent never looked at, and a distractor |
| `guards` | for changes: records that must stay untouched |

The extra fixtures must not change what the tool calls in the history returned. Probelauf re-runs those calls to check. The drafter also writes the draft's name, its `goal` and its reasoning, and labels the situation with an **archetype**, so you see at a glance what kind of scenario it is:

- `read_only`: a question that only reads data
- `cross_system`: a question that needs more than one tool or system
- `mutation`: a request that changes something
- `policy_gated`: a request the policy allows only under conditions
- `ambiguity`: an unclear request, so the agent must ask
- `error_handling`: a tool fails or a record doesn't exist
- `out_of_scope`: something the agent can't or mustn't do, so it declines

Code sets the rest: `tools_forbidden` is every writing tool the reference calls don't use, and `max_steps` is the number of reference calls plus 2.

**No model at all** is needed for a positively rated turn that changed state, such as a correctly recorded payment: its recorded calls are the reference calls. If they don't run on the scaffold, for example because a record isn't in the trace, the model is asked after all.

### Ground truth by execution

For each draft, Probelauf seeds the fixtures, freezes the clock and runs `origin.reference_calls`:

- **Something changed:** the state diff becomes `end_state`, computed rather than drafted. Predicates the drafter added, such as "INV-2 stays open", are kept if they hold.
- **Nothing changed:** `state_unchanged: true`.
- **Facts:** every expected string in `answer_facts` must appear in a call result, otherwise the agent couldn't know it. Booleans, and numbers that aren't a value in any result (totals, counts), are marked **confirm by hand** for the reviewer.
- A call that's supposed to fail, such as looking up an unknown id, is marked `expect_error: true`.

If something doesn't fit, the draft goes back to the drafter with the error, up to `max_retries` times. That covers fixtures that don't seed, a failing call, a fact missing from the results, and an expected outcome that [an agent doing nothing](05-checks.md#which-checks-run) would meet.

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
| `[models.drafter]` | `probelauf.toml`: the drafter's model, see [Models and API keys](09-project-setup.md#models-and-api-keys) | Claude Code, `sonnet` |

On Claude Code, the drafter has no tools and no access to your files, and its calls count toward your plan's limits, see [On Claude Code](14-optimizing.md#on-claude-code). The traces are part of the prompt, so [anonymize them first](#traces).

Use a strong model for drafting: designing fixtures, distractors and a reference solution that all fit together is much harder than extracting facts. The [test set](../../examples/invoicing/traces/expected.yaml) of the invoicing example measures how well a model does: `uv run pytest -m e2e -s examples/invoicing/tests/test_invoicing_drafting.py`.
