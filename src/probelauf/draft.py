"""The scenario drafter: turns one cut trace into a draft scenario.

Most of a scenario follows mechanically from the trace (see :mod:`probelauf.scaffold`):
clock, history, the message under test and the fixtures the trace shows. The drafter model
adds only what needs judgment, as a small :class:`DraftProposal`: the correct tool calls per
policy, the facts the reply must state, records the trace doesn't show, and guards. Then
code runs the calls (:func:`~probelauf.truth.compute_ground_truth`) and derives the expected
state, ``tools_forbidden`` and ``max_steps``. Errors go back to the model until the draft is
consistent or the retries are used.

A positively rated turn that changed state needs no model at all: its recorded calls are
the reference solution. The model is asked only if that doesn't work.
"""

import calendar
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal, Protocol, runtime_checkable

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from probelauf.adapters import DraftingEnvironment, EnvironmentDescription
from probelauf.config import AgentConfig
from probelauf.cut import Cut
from probelauf.scaffold import Scaffold, ScaffoldError, build_scaffold
from probelauf.scenario import Fact, Scenario, StatePredicate
from probelauf.trace import Trace
from probelauf.truth import GroundTruth, GroundTruthError, compute_ground_truth

Archetype = Literal[
    "read_only",
    "cross_system",
    "mutation",
    "policy_gated",
    "ambiguity",
    "error_handling",
    "out_of_scope",
]
"""The kind of situation a scenario tests."""

RECORDED = "recorded calls"
""":attr:`DraftResult.model` of a draft made from the recorded calls, without a model."""

MAX_RESULT_CHARS = 1500
"""Tool results in the trace are cut to this length in the prompt."""

STEP_SLACK = 2
"""``max_steps`` is the number of reference calls plus this."""

_SLUG = re.compile(r"[^a-z0-9]+")


class DraftError(ValueError):
    """A proposal can't be turned into a valid scenario. The message goes back to the model."""


@runtime_checkable
class DraftModel(Protocol):
    """The model behind the drafter, e.g. :class:`~probelauf.llm.JsonCompleter`."""

    @property
    def model(self) -> str:
        """str: Model name, recorded in the review file."""
        ...

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
        """Return the reply to ``messages``, a JSON object matching ``schema``.

        Args:
            messages (list[dict[str, str]]): Chat messages.
            schema (dict[str, Any]): JSON schema of the reply.

        Returns:
            str: The reply text.
        """
        ...


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposedCall(_Model):
    """One tool call of the proposed reference solution.

    Attributes:
        name (str): Tool name.
        args (dict[str, Any]): Exact arguments.
        expect_error (bool): The call is supposed to fail, e.g. for an unknown id.
    """

    name: str
    args: dict[str, Any] = {}
    expect_error: bool = False


class DraftProposal(_Model):
    """The judgment part of a draft, as the model returns it.

    Attributes:
        reasoning (str): What the user wants, what the trace's agent did right or wrong,
            and why the expectations follow from the policy. Shown to the reviewer.
        slug (str): Short kebab-case name; the scenario id is ``<slug>-001``.
        goal (str): What the user wants, in one sentence.
        archetype (Archetype): The kind of situation, see :data:`Archetype`.
        cut_turn (int | None): The turn under test; only asked for when the trace is rated
            as a whole, otherwise it's set from the cut.
        reference_calls (list[ProposedCall]): The correct tool calls for the turn under test.
        answer_facts (dict[str, Fact] | None): Facts the reply must state, if any.
        extra_fixtures (dict[str, list[dict[str, Any]]]): Rows to add to the scaffold's
            fixtures; a row with an existing ``id`` replaces it.
        guards (list[StatePredicate]): Records that must stay as they are, for requests that
            change something.
    """

    reasoning: str
    slug: str
    goal: str
    archetype: Archetype
    cut_turn: int | None = None
    reference_calls: list[ProposedCall] = []
    answer_facts: dict[str, Fact] | None = None
    extra_fixtures: dict[str, list[dict[str, Any]]] = {}
    guards: list[StatePredicate] = Field(default=[])


@dataclass(frozen=True)
class DraftInputs:
    """Everything the drafter knows besides the trace.

    Attributes:
        description (EnvironmentDescription): Tools and fixture tables.
        policy (AgentConfig): The reference config whose content defines the expected
            behaviour.
        rejections (list[str]): Reasons reviewers gave for rejecting earlier drafts.
        rejections_by_trace (dict[str, list[str]]): Trace id to the reasons its own earlier
            drafts were rejected for, when it's drafted again (``reject --redraft``).
    """

    description: EnvironmentDescription
    policy: AgentConfig
    rejections: list[str] = field(default_factory=list)
    rejections_by_trace: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class DraftResult:
    """The outcome of :func:`draft_scenario` for one trace.

    Attributes:
        trace (Trace): The source trace.
        cut (Cut): The cut it started from.
        attempts (int): Model calls made; 0 if the recorded calls were enough.
        errors (list[str]): Why earlier attempts were rejected, in order.
        model (str): The drafter model, or :data:`RECORDED`.
        proposal (DraftProposal | None): The accepted proposal, with ``cut_turn`` set.
        scaffold (Scaffold | None): The scaffold of the accepted draft.
        truth (GroundTruth | None): Ground truth of the accepted draft, with the final
            scenario in :attr:`~probelauf.truth.GroundTruth.scenario`.
    """

    trace: Trace
    cut: Cut
    attempts: int
    errors: list[str]
    model: str
    proposal: DraftProposal | None = None
    scaffold: Scaffold | None = None
    truth: GroundTruth | None = None

    @property
    def scenario(self) -> Scenario | None:
        """Scenario | None: The finished draft, ``None`` if drafting failed."""
        return self.truth.scenario if self.truth else None


def draft_scenario(
    trace: Trace,
    cut: Cut,
    inputs: DraftInputs,
    model: DraftModel,
    env: DraftingEnvironment,
    *,
    taken_ids: set[str],
    max_retries: int = 2,
    on_attempt: Callable[[int, str | None], None] | None = None,
) -> DraftResult:
    """Draft one scenario from a trace, retrying with the error until it's consistent.

    Args:
        trace (Trace): The source trace.
        cut (Cut): From :func:`~probelauf.cut.select_cut`.
        inputs (DraftInputs): Tools, tables, policy and rejection reasons.
        model (DraftModel): The drafter model.
        env (DraftingEnvironment): Set up; used to seed and run the reference calls.
        taken_ids (set[str]): Scenario and draft ids already in use.
        max_retries (int): Further model attempts after the first invalid one.
        on_attempt (Callable[[int, str | None], None] | None): Called after each model
            attempt with its number and the error, or ``None`` if it was accepted.

    Returns:
        DraftResult: With :attr:`DraftResult.scenario` set on success.

    Raises:
        LlmError: The model server failed.
    """
    errors: list[str] = []
    if (recorded := _from_recorded_calls(trace, cut, inputs, env, taken_ids, errors)) is not None:
        return recorded

    scaffold = None
    if cut.turn is not None:
        try:
            scaffold = build_scaffold(trace, cut.turn, inputs.description)
        except ScaffoldError as e:
            return DraftResult(trace, cut, 0, [str(e)], model.model)
    messages = build_messages(trace, cut, scaffold, inputs)
    schema = DraftProposal.model_json_schema()
    for attempt in range(1, max_retries + 2):
        reply = model.complete(messages, schema)
        try:
            proposal = _parse(reply)
            proposal, used = _with_cut(proposal, trace, cut, scaffold, inputs.description)
            truth = _finish(proposal, used, trace, inputs.description, env, taken_ids)
        except (DraftError, GroundTruthError) as e:
            errors.append(str(e))
            if on_attempt is not None:
                on_attempt(attempt, str(e))
            messages += [
                {"role": "assistant", "content": reply},
                {
                    "role": "user",
                    "content": f"That draft was rejected: {e}\n\n"
                    "Fix it and reply with the complete JSON object again.",
                },
            ]
            continue
        if on_attempt is not None:
            on_attempt(attempt, None)
        return DraftResult(trace, cut, attempt, errors, model.model, proposal, used, truth)
    return DraftResult(trace, cut, max_retries + 1, errors, model.model)


def _from_recorded_calls(
    trace: Trace,
    cut: Cut,
    inputs: DraftInputs,
    env: DraftingEnvironment,
    taken_ids: set[str],
    errors: list[str],
) -> DraftResult | None:
    """A draft from a positively rated turn that changed state, or ``None``."""
    if cut.turn is None or cut.rating != "positive":
        return None
    calls = trace.turns[cut.turn].tool_calls
    writes = _writes(inputs.description)
    if not any(c.name in writes for c in calls) or any(c.error for c in calls):
        return None
    try:
        scaffold = build_scaffold(trace, cut.turn, inputs.description)
        first_write = next(c.name for c in calls if c.name in writes)
        proposal = DraftProposal(
            reasoning="The turn was rated positive and changed state, so its recorded tool "
            "calls are the reference solution and the expected state is their effect.",
            slug=first_write.replace("_", "-"),
            goal=scaffold.opening_message.splitlines()[0][:200],
            archetype="mutation",
            cut_turn=cut.turn,
            reference_calls=[ProposedCall(name=c.name, args=c.args) for c in calls],
        )
        truth = _finish(proposal, scaffold, trace, inputs.description, env, taken_ids)
    except (ScaffoldError, DraftError, GroundTruthError) as e:
        errors.append(f"recorded calls aren't enough, asking the drafter: {e}")
        return None
    return DraftResult(trace, cut, 0, errors, RECORDED, proposal, scaffold, truth)


def _parse(reply: str) -> DraftProposal:
    text = reply.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        return DraftProposal.model_validate(json.loads(text))
    except json.JSONDecodeError as e:
        raise DraftError(f"the reply isn't valid JSON: {e}") from e
    except ValidationError as e:
        raise DraftError(f"the JSON doesn't match the schema: {_short(e)}") from e


def _with_cut(
    proposal: DraftProposal,
    trace: Trace,
    cut: Cut,
    scaffold: Scaffold | None,
    description: EnvironmentDescription,
) -> tuple[DraftProposal, Scaffold]:
    """Set the proposal's cut turn and return the scaffold for it."""
    if scaffold is not None:
        return proposal.model_copy(update={"cut_turn": scaffold.cut_turn}), scaffold
    assistant = [i for i, t in enumerate(trace.turns) if t.role == "assistant"]
    if proposal.cut_turn not in assistant:
        raise DraftError(
            f"cut_turn {proposal.cut_turn} isn't an assistant turn; choose one of {assistant}"
        )
    try:
        return proposal, build_scaffold(trace, proposal.cut_turn, description)
    except ScaffoldError as e:
        raise DraftError(str(e)) from e


def _finish(
    proposal: DraftProposal,
    scaffold: Scaffold,
    trace: Trace,
    description: EnvironmentDescription,
    env: DraftingEnvironment,
    taken_ids: set[str],
) -> GroundTruth:
    """Assemble the scenario, run the reference calls and derive the rest of ``expected``."""
    _check_columns(proposal.extra_fixtures, description.tables)
    writes = _writes(description)
    reads_only = not any(c.name in writes for c in proposal.reference_calls)
    expected: dict[str, Any] = {}
    if proposal.answer_facts:
        expected["answer_facts"] = proposal.answer_facts
    if proposal.guards:
        expected["end_state"] = [g.model_dump(exclude_defaults=True) for g in proposal.guards]
    elif not proposal.answer_facts or reads_only:
        expected["state_unchanged"] = True  # placeholder; ground truth derives the state
    scenario = to_scenario(proposal, scaffold, trace, expected, taken_ids)

    truth = compute_ground_truth(env, scenario, derive_state=True)
    used = {c.name for c in proposal.reference_calls}
    forbidden = sorted((writes - used) if truth.diff else writes)
    final = truth.scenario.expected.model_copy(
        update={
            "tools_forbidden": forbidden,
            "max_steps": len(proposal.reference_calls) + STEP_SLACK,
        }
    )
    return GroundTruth(
        scenario=truth.scenario.model_copy(update={"expected": final}),
        calls=truth.calls,
        diff=truth.diff,
        checked_facts=truth.checked_facts,
        unchecked_facts=truth.unchecked_facts,
    )


def to_scenario(
    proposal: DraftProposal,
    scaffold: Scaffold,
    trace: Trace,
    expected: dict[str, Any],
    taken_ids: set[str],
) -> Scenario:
    """Build the draft scenario from the scaffold and the proposal.

    Args:
        proposal (DraftProposal): The judgment part.
        scaffold (Scaffold): The mechanical part.
        trace (Trace): The source trace.
        expected (dict[str, Any]): The ``expected`` block before ground truth.
        taken_ids (set[str]): Ids that are already used.

    Returns:
        Scenario: A valid scenario with ``origin`` set, before ground truth.

    Raises:
        DraftError: The scenario is invalid, e.g. an extra fixture table is unknown.
    """
    data = {
        "id": unique_id(proposal.slug, taken_ids),
        "version": 1,
        "clock": scaffold.clock,
        "user": {
            "history": [m.model_dump() for m in scaffold.history],
            "opening_message": scaffold.opening_message,
            "goal": proposal.goal,
        },
        "fixtures": merge_fixtures(scaffold.fixtures, proposal.extra_fixtures),
        "expected": expected,
        "origin": {
            "source_traces": [trace.id],
            "cut_turn": scaffold.cut_turn,
            "reference_calls": [
                c.model_dump(exclude_defaults=True) for c in proposal.reference_calls
            ],
        },
    }
    try:
        return Scenario.model_validate(data)
    except ValidationError as e:
        raise DraftError(f"the scenario is invalid: {_short(e)}") from e


def merge_fixtures(
    base: dict[str, list[dict[str, Any]]], extra: dict[str, list[dict[str, Any]]]
) -> dict[str, list[dict[str, Any]]]:
    """Add rows to fixtures; a row whose ``id`` already exists replaces that row.

    Args:
        base (dict[str, list[dict[str, Any]]]): The scaffold's fixtures.
        extra (dict[str, list[dict[str, Any]]]): Rows from the drafter.

    Returns:
        dict[str, list[dict[str, Any]]]: The merged fixtures; ``base`` is unchanged.
    """
    merged = {table: [dict(r) for r in rows] for table, rows in base.items()}
    for table, rows in extra.items():
        target = merged.setdefault(table, [])
        for row in rows:
            same = [i for i, r in enumerate(target) if "id" in row and r.get("id") == row["id"]]
            if same:
                target[same[0]] = dict(row)
            else:
                target.append(dict(row))
    return merged


def unique_id(slug: str, taken: set[str]) -> str:
    """Turn a slug into the first free id ``<slug>-001``, ``<slug>-002``, ...

    Args:
        slug (str): Any text; it's lowercased and reduced to kebab case.
        taken (set[str]): Ids that are already used.

    Returns:
        str: A valid, unused scenario id.
    """
    base = _SLUG.sub("-", slug.lower()).strip("-") or "draft"
    base = re.sub(r"-\d{3}$", "", base)[:60].strip("-")
    n = 1
    while f"{base}-{n:03d}" in taken:
        n += 1
    return f"{base}-{n:03d}"


def reference_dates(clock: str) -> dict[str, str]:
    """Compute the dates relative requests usually mean, from the frozen clock.

    Args:
        clock (str): ISO 8601 timestamp.

    Returns:
        dict[str, str]: Label to ``YYYY-MM-DD``, e.g. ``"3 months ago"``.
    """
    today = datetime.fromisoformat(clock.replace("Z", "+00:00")).date()
    last_month = _months_back(today.replace(day=1), 1)
    return {
        "today": today.isoformat(),
        "yesterday": (today - timedelta(days=1)).isoformat(),
        "7 days ago": (today - timedelta(days=7)).isoformat(),
        "30 days ago": (today - timedelta(days=30)).isoformat(),
        "1 month ago": _months_back(today, 1).isoformat(),
        "2 months ago": _months_back(today, 2).isoformat(),
        "3 months ago": _months_back(today, 3).isoformat(),
        "6 months ago": _months_back(today, 6).isoformat(),
        "1 year ago": _months_back(today, 12).isoformat(),
        "start of this month": today.replace(day=1).isoformat(),
        "start of last month": last_month.isoformat(),
        "end of last month": (today.replace(day=1) - timedelta(days=1)).isoformat(),
        "start of this year": today.replace(month=1, day=1).isoformat(),
    }


def build_messages(
    trace: Trace, cut: Cut, scaffold: Scaffold | None, inputs: DraftInputs
) -> list[dict[str, str]]:
    """Build the drafter conversation: instructions, then the trace, scaffold and context.

    Args:
        trace (Trace): The source trace.
        cut (Cut): Which turn is under test, or that the model has to pick it.
        scaffold (Scaffold | None): The scaffold, if the turn under test is known.
        inputs (DraftInputs): Tools, tables, policy and rejection reasons.

    Returns:
        list[dict[str, str]]: A system and a user message.
    """
    d = inputs.description
    tools = [
        {
            "name": t.name,
            "writes": t.read_only is False,
            "description": t.description,
            "arguments": t.input_schema.get("properties", {}),
            "required": t.input_schema.get("required", []),
        }
        for t in d.tools
    ]
    clock = trace.timestamp.isoformat().replace("+00:00", "Z")
    dates = "\n".join(f"- {label}: {day}" for label, day in reference_dates(clock).items())
    parts = [
        "## Policy\n\nThe reference agent config. Its instructions define the correct "
        f"behaviour.\n\n```yaml\n{yaml.safe_dump(inputs.policy.data, sort_keys=False)}```",
        f"## Tools\n\n```json\n{json.dumps(tools, indent=1, ensure_ascii=False)}\n```",
        f"## Tables\n\n```json\n{json.dumps(d.tables)}\n```\n\n{d.notes}".rstrip(),
        f"## Dates\n\nThe clock is frozen at {clock}. Use these dates for relative "
        f"periods; don't compute your own.\n\n{dates}",
        f"## Trace {trace.id}\n\nOverall feedback: {_feedback(trace.feedback)}.\n\n"
        + render_trace(trace),
    ]
    if scaffold is not None:
        world = {
            "history": [m.model_dump() for m in scaffold.history],
            "opening_message": scaffold.opening_message,
            "fixtures": scaffold.fixtures,
        }
        parts.append(
            f"## Scaffold\n\nThe turn under test is [{scaffold.cut_turn}] ({cut.reason}). This "
            "part of the scenario is already built from the trace; don't repeat it.\n\n"
            f"```yaml\n{yaml.safe_dump(world, sort_keys=False, allow_unicode=True)}```"
        )
    else:
        parts.append(
            "## Turn under test\n\nThe trace was rated negative as a whole. Find the first "
            "assistant turn that violates the policy or is wrong, give it as cut_turn, and "
            "say why in reasoning. The fixtures will be the records in the tool results "
            "before that turn; add what's missing in extra_fixtures."
        )
    if inputs.rejections:
        reasons = "\n".join(f"- {r}" for r in inputs.rejections)
        parts.append(f"## Reviewers rejected earlier drafts for these reasons\n\n{reasons}")
    if own := inputs.rejections_by_trace.get(trace.id):
        reasons = "\n".join(f"- {r}" for r in own)
        parts.append(
            "## This trace was drafted before, and the draft was rejected\n\n"
            f"{reasons}\n\nAvoid these mistakes this time."
        )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def render_trace(trace: Trace) -> str:
    """Render a trace with turn indices, tool calls and feedback, for prompts and reviews.

    Args:
        trace (Trace): The trace.

    Returns:
        str: One block per turn, ``[i] role: text``, tool calls indented below.
    """
    lines: list[str] = []
    for i, turn in enumerate(trace.turns):
        if turn.role == "user":
            lines.append(f"[{i}] user: {turn.content}")
            continue
        lines.append(f"[{i}] assistant (feedback: {_feedback(turn.feedback)}):")
        for call in turn.tool_calls:
            outcome = f"error: {call.error}" if call.error else _clip(call.result)
            lines.append(f"      tool {call.name}({_json(call.args)}) -> {outcome}")
        lines.append(f"      reply: {turn.content}")
    return "\n".join(lines)


def _check_columns(fixtures: dict[str, list[dict[str, Any]]], tables: dict[str, list[str]]) -> None:
    """Raise :exc:`DraftError` for an unknown table or column in ``fixtures``."""
    problems = []
    for table, rows in fixtures.items():
        if table not in tables:
            problems.append(f"unknown table {table!r} (tables: {', '.join(tables)})")
            continue
        unknown = sorted({c for r in rows for c in r} - set(tables[table]))
        if unknown:
            problems.append(
                f"unknown column(s) in {table}: {', '.join(unknown)} "
                f"(columns: {', '.join(tables[table])})"
            )
    if problems:
        raise DraftError("extra_fixtures: " + "; ".join(problems))


def _writes(description: EnvironmentDescription) -> set[str]:
    return {t.name for t in description.tools if t.read_only is False}


def _months_back(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


def _feedback(feedback: Any) -> str:
    if feedback is None:
        return "none"
    return feedback.rating + (f' ("{feedback.comment}")' if feedback.comment else "")


def _clip(value: Any) -> str:
    text = _json(value)
    return text if len(text) <= MAX_RESULT_CHARS else text[:MAX_RESULT_CHARS] + " …(cut)"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _short(e: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, err['loc'])) or '(root)'}: {err['msg']}" for err in e.errors()[:8]
    )


SYSTEM_PROMPT = """\
You help turn a recorded production conversation (a trace) into a regression test for a \
tool-using support agent. Reply with one JSON object only.

The test checks one assistant turn. Its history, the user message under test and the \
records from the trace (the scaffold) are already built. Your part is the judgment: what a \
correct agent does in that turn, according to the policy. The agent in the trace may have \
been wrong, even when the user liked the answer. Never copy its reply or its tool calls.

Fields:
- reference_calls: the tool calls a correct agent makes in the turn under test, with exact \
arguments. They are executed against the fixtures and must succeed, except calls marked \
expect_error: true (e.g. an id that doesn't exist). For relative periods, use the listed \
dates. Empty if a correct agent calls no tool (e.g. it must decline).
- answer_facts: only the facts that answer the user's question, as bare values. Name \
yes/no facts has_... or is_... and give them as booleans; give sets of records as lists of \
ids named after what they are (unpaid: [INV-1]). Never use ids as keys. If the agent must \
ask a clarifying question or decline, give exactly one boolean (asked_which_customer: true, \
declined: true). Null for pure actions, where the state change is the result.
- extra_fixtures: rows to add, table by table, using only the listed columns and keeping \
the ids and names from the trace:
  1. records the reference calls need that the scaffold lacks (e.g. the customer of an \
invoice);
  2. records the trace's agent never saw. Check its tool arguments for filters the user \
didn't ask for: the records such a filter excluded are probably missing from the trace. \
Add them;
  3. one distractor where a careless agent would go wrong (a record just outside a date \
window, a similar name).
  Never add rows that the tool calls in the history would return: the agent already saw \
those results, and the fixtures must not contradict them.
- guards: for requests that change something, records that must stay as they are, as \
{table, where, equals}. The state change itself is computed; don't describe it.
- archetype, slug (short kebab-case name), goal (one sentence), reasoning (two to four \
sentences: what the user wants, what the trace's agent did right or wrong, why the expected \
outcome follows from the policy).

The writing tools a correct agent doesn't use are forbidden automatically, and max_steps \
is computed."""
