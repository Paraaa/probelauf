---
name: probelauf-review
description: Goes through Probelauf's draft scenarios with the user, one at a time. Reads each draft and its review file, explains in plain words what it tests and what it expects, points out doubtful parts, edits a draft on request, and runs `probelauf approve` or `probelauf reject` once the user has decided. Use when the user wants to review, approve or reject drafts, mentions `probelauf drafts`, .probelauf/drafts/ or review files, or asks what a drafted scenario checks.
---

# Review Probelauf drafts with the user

Goal: every draft the user looked at is approved, rejected with a reason, or edited and approved. The user decides; you prepare the decision and carry it out.

## Rules

- **The user decides each draft.** Run `probelauf approve ID` or `probelauf reject ID --reason '...'` only after you went through that draft together and the user said what to do with it. Never decide on your own judgment, and never approve a whole batch unless the user names the drafts and says so.
- **Never run `probelauf release`.** Freezing a benchmark is the user's step.
- **Ground truth comes from the system, not from you.** The expected state was computed by running the reference calls. Don't change expected values because they look wrong to you; explain why they look wrong and let the user decide. If the reference calls themselves are wrong, suggest rejecting with `--redraft` and a reason, so the expected state is computed again from better calls.
- **Read the files, don't guess.** Every claim you make about a draft comes from its YAML or its review file.

## Workflow

1. **List the drafts.** `probelauf drafts -f json`. Tell the user how many there are and which failed validation. Ask which to start with if there are many; otherwise go in order.
2. **For each draft, read both files** in `.probelauf/drafts/`: `<id>.yaml` (the scenario) and `<id>.review.md` (the evidence).
3. **Explain it in a few lines**, in the user's language:
   - What the user in the conversation asks, and at which turn the test starts.
   - What a correct agent should do: the reference calls, and whether it should change data, answer, ask back or refuse.
   - What is checked: the expected end state, the `answer_facts`, forbidden tools, the step budget.
4. **Point out what needs the user's judgment**, the four checks of the review file:
   - Fixtures the drafter added (not from the trace): do they make sense, is the distractor a real trap?
   - Facts marked *confirm by hand* (`unchecked_facts`): booleans and computed numbers nobody checked. Check them against the reference calls' results and say what you found.
   - The validation result: if even the policy config's agent failed, the draft is probably wrong or too strict. Show the failed checks.
   - The expected outcome: correct per the policy, or only what the old agent happened to do?
5. **Ask for the decision**: approve, edit, or reject. Suggest one with a short reason.
6. **Carry it out:**
   - Approve: `probelauf approve <id>`.
   - Edit: change the YAML as the user asks, show the diff, then approve once the user agrees. `approve` validates the edited scenario.
   - Reject: `probelauf reject <id> --reason '<the user's reason>'`; add `--redraft` if the user wants the trace drafted again. The reason is shown to the drafter later, so write it as a rule ("the agent must ask when two customers match"), not as a complaint.
7. **Next draft.** At the end, summarize what was approved, edited and rejected, and suggest `probelauf validate` and, if the user wants a new benchmark version, that *they* run `probelauf release`.

## Commands

```bash
probelauf drafts [-f json]                       # list drafts and their validation status
probelauf approve ID                             # validate and move to scenarios/
probelauf reject ID --reason "..." [--redraft]   # delete, and tell the drafter why
probelauf validate                               # check all scenarios after editing
```

Details: the Probelauf documentation, page "Drafting from traces", section "Review".
