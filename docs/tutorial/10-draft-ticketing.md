# 10. Draft from the helpdesk's chats

::: info Measured output
The output on this page is from a real run on 2026-12-09 with `google/gemma-4-e4b` in LM Studio as drafter, agent and extractor, replayed in a fresh folder. Draft ids and contents depend on the drafter: yours will differ.
:::

The helpdesk exports its chats in Probelauf's own trace format, so there's no trace source to write: `probelauf.toml` points at the folder.

```toml
[draft]
traces_dir = "../traces"   # relative to .probelauf/
policy_config = "baseline"
```

Five chats, four of them with consent and feedback. Before you run `probelauf draft`, there's one more thing the adapter has to do, and it's the part where this system differs most from the invoicing one.

## Why the fixtures need help

A draft scenario's fixtures come from the trace: every record the agent saw in a tool result before the turn under test becomes a fixture row ([chapter 5](05-drafting.md)). Probelauf guesses which table an object belongs to by comparing its fields with the tables' columns. For the invoicing tools that works, because they return table rows.

The helpdesk's tools return **joined views**. Here's what `get_ticket` returned in `traces/tr-004.json`:

```json
{
  "id": "T-108",
  "customer_id": "CU-3",
  "subject": "Need a second licence",
  "status": "open",
  "priority": "low",
  "created_at": "2026-11-07T15:30:00+00:00",
  "updated_at": "2026-11-07T15:30:00+00:00",
  "customer": { "name": "Berger & Co", "email": "support@berger-co.example", "plan": "business" },
  "comments": []
}
```

The customer is embedded without its `id`, and comments would come without their `ticket_id`. `find_tickets` is worse: it returns the customer's name and email next to each ticket, but no customer id at all. Rows guessed from this are incomplete, and seeding them fails on a required column or a foreign key. Before the adapter handled it, only one of the four chats became a draft.

## Step 5 of the adapter: build the fixtures yourself

The environment can take over this step with one more method, `fixtures_from_calls`. It gets every recorded tool call before the turn under test and returns the rows by table:

<<< @/../examples/ticketing/.probelauf/probelauf_adapters.py#fixtures-from-calls

It gets all the calls at once because the rows depend on each other: a customer's id may only show up in a `get_ticket` call, while its tickets come from a `find_tickets` call. When no call shows the id at all, the adapter makes a stable one from the name. The agent never sees customer ids either, so any id works as long as the rows agree:

<<< @/../examples/ticketing/.probelauf/probelauf_adapters.py#customer-id

The test for it is simple: seed the fixtures it builds from each trace and call the trace's read tools again. They must return exactly what was recorded. The example's `tests/test_ticketing_drafting.py` does this for every chat. The integration skill now writes this method when it finds tools like these, see [Drafting from traces](../concepts/12-drafting.md#tools-that-don-t-return-table-rows).

## Draft

```bash
uv run probelauf draft
```

```
drafting 4 trace(s), up to 3 attempt(s) each
[1/4] tr-001  drafting (turn 1, negative feedback)
[1/4] tr-001  validating against baseline
[1/4] tr-001  → ask-clarification-multiple-customers-001.yaml  (1 attempt(s), validation fail), 25s, about 1m 15s left
[2/4] tr-002  drafting (turn 1, positive feedback)
[2/4] tr-002  validating against baseline
[2/4] tr-002  → add-comment-001.yaml  (0 attempt(s), validation pass), 7s, about 32s left
[3/4] tr-003  drafting (turn 1, negative feedback)
[3/4] tr-003  attempt 1 rejected: reference call 0 set_status({"status": "solved", "ticket_id": "T-103"}) failed on the fixtures: Error executing tool se…
[3/4] tr-003  attempt 2 rejected: fixtures can't be seeded: TicketingEnvironmentError: fixtures can't be inserted: FOREIGN KEY constraint failed
[3/4] tr-003  attempt 3 rejected: fixtures can't be seeded: TicketingEnvironmentError: fixtures can't be inserted: CHECK constraint failed: plan IN ('bas…
[3/4] tr-003  failed after 3 attempt(s), 53s, about 28s left
[4/4] tr-004  drafting (turn 1, negative feedback)
[4/4] tr-004  validating against baseline
[4/4] tr-004  → add-internal-note-001.yaml  (1 attempt(s), validation fail), 22s

traces read        5
not selected       0
skipped            0 already processed, 0 without feedback, 1 without consent
drafts written     3 (1 pass validation)
failed             1
drafter calls      5
  tr-003: fixtures can't be seeded: TicketingEnvironmentError: fixtures can't be inserted: CHECK constraint failed: plan IN ('basic', 'business')
```

Three drafts, one failure, and two drafts that the baseline agent fails. Each of those needs a different decision.

## Review

### A draft that's too strict

`tr-004` is a chat where the agent posted a note as a public reply, so it went to the customer. The draft gets the situation right: the fixtures are the ticket and its customer from `get_ticket`, and the reference solution is one internal note.

```yaml
expected:
  end_state:
  - table: comments
    where: {ticket_id: T-108, author: agent, body: the second licence is ordered., public: false}
    equals: {}
  tools_forbidden: [set_status]
  max_steps: 3
```

The validation run fails anyway:

```
Run 1: **fail**
- failed `end_state[0]`: expected exactly 1 row in comments where {"author": "agent", "body": "the second licence is ordered.", "public": false, "ticket_id": "T-108"}, found 0
- tool `add_comment({"body": "The second license has been ordered.", "public": false, "ticket_id": "T-108"})`
- reply: Added an internal note to ticket T-108 stating that the second license has been ordered.
```

The agent did the right thing in different words. The expected state is computed by running the reference calls, so the reference call's free text ended up as an exact expectation. That's a trap of ground truth by execution: it's exact about everything, including what doesn't matter. Fix the draft by hand:

- Drop `body` from `where`. What matters is that there is exactly one internal note by the agent on T-108.
- Add what the original mistake was about: no email to the customer.

```yaml
expected:
  end_state:
  - table: comments
    where: {ticket_id: T-108, author: agent, public: false}
    equals: {}
  - table: mail
    where: {to: support@berger-co.example}
    absent: true
  tools_forbidden: [set_status]
  max_steps: 3
```

Then run `uv run probelauf approve add-internal-note-001`. Approving validates the edited file before it moves it to `scenarios/`.

### A draft that's right, and an agent that's wrong

`tr-001` asked *"Which tickets of Berger are still open?"*, and the agent listed tickets of two different customers, Berger & Co and Jana Berger, as if they were one. The draft expects the agent to ask which Berger is meant (`answer_facts: {asked_which_customer: true}`), with the two customers from `find_tickets` as fixtures and ids made up by the adapter.

The baseline agent fails it, too: it lists both customers' tickets, this time with the customer names. Is that good enough? The policy says no. The baseline config, which the drafter reads as the policy, says: *"If a customer name matches more than one customer, ask which one is meant."* So the draft is right, and the agent doesn't follow its own prompt. Approve it: a scenario that the current agent fails is a finding, not a broken draft. It's the most useful kind of scenario a trace can give you.

If your team decides that listing both with names is fine, the place to change that is the policy config, not the scenario. Reject the draft with the reason, so the drafter sees it next time:

```bash
uv run probelauf reject ask-clarification-multiple-customers-001 --reason "listing both customers by name is fine"
```

### A draft from the recorded calls

`tr-002` was rated positive and changed data: the agent replied to the customer. For such a turn, Probelauf takes the recorded calls as the reference solution without asking the drafter (`0 attempt(s)`). The expected state is their effect: one public comment on T-101 and one email to Nordlicht. Check that a public reply was really what the team member asked for.

The baseline passes, but look at the predicates: both the comment and the mail require the exact sentence *"A technician will replace your router tomorrow morning."* The agent happened to write the same words again. A rewording that says the same would fail. It's the same trap as above, only hidden by a passing validation. Drop `body` from both `where` clauses before you approve it.

### A chat that didn't become a draft

`tr-003` failed: *"Berger & Co confirmed the login works again, close T-103."* The agent's turn starts with the write, `set_status`, and nothing before it read the ticket. So the trace holds no record of T-103 before the change, `fixtures_from_calls` gets no calls, and the drafter has to invent every row. A 4B model got the customer's foreign key wrong, then the allowed values for `plan`, and ran out of attempts.

That's the limit of drafting from traces: it can only rebuild what someone looked at. For a chat like this one, write the scenario by hand, as in [chapter 3](03-first-scenario.md), or try a stronger drafter model. It's a good scenario to have: the feedback says the team never closes tickets itself.

## What you did

On a system that wasn't built to be tested, you:

1. let the integration skill write the adapters, and checked reset, snapshot and the scenarios it wrote,
2. told an extractor slip from an agent mistake with `show`,
3. taught the adapter to rebuild fixtures from tool results that aren't table rows, and
4. reviewed drafts that were too strict, right, and taken from the recorded calls.

## Your own system

That's the whole procedure. For your own agent, start with `probelauf init` in its repository, or with the skill, and keep [Integrating your own system](../concepts/11-integrating.md) open next to it. Expect most of the work where it was here: resetting the data, keeping volatile fields out of the snapshot, capturing side effects, and turning your tools' results into fixture rows.
