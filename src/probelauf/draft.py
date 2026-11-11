"""The scenario drafter: an LLM turns one cut trace into a draft scenario.

The trace is a template, not the truth. The drafter designs fixtures for the world at the
cut, writes the expected outcome from the policy and the fixtures (never from the agent's
reply in the trace) and gives the correct tool calls as ``origin.reference_calls``. Every
proposal goes through schema validation, seeding and :func:`~probelauf.truth.
compute_ground_truth`; errors go back to the model until it's valid or the retries are used.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from probelauf.adapters import DraftingEnvironment, EnvironmentDescription
from probelauf.config import AgentConfig
from probelauf.cut import Cut
from probelauf.scenario import Scenario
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

MAX_RESULT_CHARS = 1500
"""Tool results in the trace are cut to this length in the prompt."""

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


class _Message(_Model):
    role: Literal["user", "assistant"]
    content: str


class _Call(_Model):
    name: str
    args: dict[str, Any] = {}
    expect_error: bool = False


class DraftProposal(_Model):
    """What the model returns for one trace. Turned into a :class:`~probelauf.Scenario`.

    Attributes:
        cut_turn (int): Index of the assistant turn under test.
        archetype (Archetype): The kind of situation, see :data:`Archetype`.
        reasoning (str): What the request is, what went wrong or right in the trace, and
            why the expectations are what they are. Shown to the reviewer.
        slug (str): Short kebab-case name; the scenario id is ``<slug>-001``.
        history (list): Text-only conversation before the turn under test.
        opening_message (str): The user message right before the turn under test.
        goal (str): What the user wants.
        fixtures (dict[str, list[dict[str, Any]]]): The world at the cut.
        expected (dict[str, Any]): ``answer_facts``, ``state_unchanged`` or ``end_state``,
            ``tools_forbidden``, ``max_steps``.
        reference_calls (list): The correct tool calls for the turn under test.
    """

    cut_turn: int
    archetype: Archetype
    reasoning: str
    slug: str
    history: list[_Message] = []
    opening_message: str
    goal: str
    fixtures: dict[str, list[dict[str, Any]]]
    expected: dict[str, Any]
    reference_calls: list[_Call] = []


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
        attempts (int): Model calls made.
        errors (list[str]): Why earlier attempts were rejected, in order.
        model (str): The drafter model.
        proposal (DraftProposal | None): The accepted proposal, ``None`` if none was valid.
        truth (GroundTruth | None): Ground truth of the accepted draft, with the final
            scenario in :attr:`~probelauf.truth.GroundTruth.scenario`.
    """

    trace: Trace
    cut: Cut
    attempts: int
    errors: list[str]
    model: str
    proposal: DraftProposal | None = None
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
        max_retries (int): Further attempts after the first invalid one.
        on_attempt (Callable[[int, str | None], None] | None): Called after each attempt
            with its number and the error, or ``None`` if it was accepted. For progress output.

    Returns:
        DraftResult: With :attr:`DraftResult.scenario` set on success.

    Raises:
        LlmError: The model server failed.
    """
    messages = build_messages(trace, cut, inputs)
    schema = DraftProposal.model_json_schema()
    errors: list[str] = []
    for attempt in range(1, max_retries + 2):
        reply = model.complete(messages, schema)
        try:
            proposal = _parse(reply)
            scenario = to_scenario(proposal, trace, cut, taken_ids)
            truth = compute_ground_truth(env, scenario)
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
        return DraftResult(trace, cut, attempt, errors, model.model, proposal, truth)
    return DraftResult(trace, cut, max_retries + 1, errors, model.model)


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


def to_scenario(proposal: DraftProposal, trace: Trace, cut: Cut, taken_ids: set[str]) -> Scenario:
    """Build the draft scenario from a proposal.

    Args:
        proposal (DraftProposal): The model's proposal.
        trace (Trace): The source trace, for the id and the valid cut turns.
        cut (Cut): The cut; if it names a turn, the proposal must use it.
        taken_ids (set[str]): Ids that are already used.

    Returns:
        Scenario: A valid scenario with ``origin`` set, before ground truth.

    Raises:
        DraftError: The cut turn is wrong or the scenario is invalid.
    """
    assistant = [i for i, t in enumerate(trace.turns) if t.role == "assistant"]
    if cut.turn is not None and proposal.cut_turn != cut.turn:
        raise DraftError(f"cut_turn must be {cut.turn}, the turn under test")
    if proposal.cut_turn not in assistant:
        raise DraftError(
            f"cut_turn {proposal.cut_turn} isn't an assistant turn; choose one of {assistant}"
        )
    data = {
        "id": unique_id(proposal.slug, taken_ids),
        "version": 1,
        "clock": trace.timestamp.isoformat().replace("+00:00", "Z"),
        "user": {
            "history": [m.model_dump() for m in proposal.history],
            "opening_message": proposal.opening_message,
            "goal": proposal.goal,
        },
        "fixtures": proposal.fixtures,
        "expected": proposal.expected,
        "origin": {
            "source_traces": [trace.id],
            "cut_turn": proposal.cut_turn,
            "reference_calls": [
                c.model_dump(exclude_defaults=True) for c in proposal.reference_calls
            ],
        },
    }
    try:
        return Scenario.model_validate(data)
    except ValidationError as e:
        raise DraftError(f"the scenario is invalid: {_short(e)}") from e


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


def build_messages(trace: Trace, cut: Cut, inputs: DraftInputs) -> list[dict[str, str]]:
    """Build the drafter conversation: instructions, then the trace and its context.

    Args:
        trace (Trace): The source trace.
        cut (Cut): Which turn is under test, or that the model has to pick it.
        inputs (DraftInputs): Tools, tables, policy and rejection reasons.

    Returns:
        list[dict[str, str]]: A system and a user message.
    """
    d = inputs.description
    tools = [
        {
            "name": t.name,
            "description": t.description,
            "read_only": t.read_only,
            "input_schema": t.input_schema,
        }
        for t in d.tools
    ]
    if cut.turn is not None:
        target = f"The turn under test is [{cut.turn}] ({cut.reason}). Use cut_turn {cut.turn}."
    else:
        target = (
            "The trace was rated negative as a whole. Find the first assistant turn that "
            "violates the policy or is wrong, use it as cut_turn, and say why in reasoning."
        )
    parts = [
        "## Policy\n\nThe reference agent config. Its instructions define the correct "
        f"behaviour.\n\n```yaml\n{yaml.safe_dump(inputs.policy.data, sort_keys=False)}```",
        f"## Tools\n\n```json\n{json.dumps(tools, indent=1, ensure_ascii=False)}\n```",
        f"## Fixture tables\n\n```json\n{json.dumps(d.tables)}\n```\n\n{d.notes}".rstrip(),
        f"## Trace {trace.id}\n\nStarted {trace.timestamp.isoformat()}; "
        f"overall feedback: {_feedback(trace.feedback)}.\n\n{render_trace(trace)}",
        f"## Task\n\n{target}",
    ]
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
You write regression test scenarios for a tool-using support agent, starting from a recorded \
production conversation (a trace). Reply with one JSON object only.

A scenario tests one assistant turn: given the conversation before it (history), the next \
user message (opening_message) and a seeded world (fixtures), the agent must reach the \
expected outcome. The trace is a template, not the truth: the agent in the trace may have \
been wrong, even when the user liked the answer.

Rules:
1. Expected outcome: derive it from the policy and the fixtures. Never copy the agent's \
reply or its tool calls from the trace.
2. history: the turns before the turn under test, as plain text, starting with a user \
message, alternating, ending with an assistant message. Merge consecutive messages of the \
same role. Empty if the turn under test answers the first user message. If an earlier \
assistant message in the trace was wrong, correct it so the history is consistent with the \
fixtures.
3. opening_message: the user message right before the turn under test.
4. fixtures: a small, complete world for this request, using only the listed tables and \
columns. Keep the ids, names and values from the trace. Include every record the correct \
tool calls need, plus one or two distractors where an agent is likely to go wrong (a record \
just outside a date window, a similar name, a record that must not be touched). The \
fixtures are the world at the turn under test: if earlier turns changed something (e.g. \
marked an invoice paid), the fixtures already contain that change.
5. reference_calls: the correct tool calls for the turn under test, per the policy, with \
exact arguments. They are executed against the fixtures and must succeed, except calls \
marked expect_error: true (e.g. looking up an id that doesn't exist). Use the tool that \
gives the current date if the request depends on it; the clock is the trace's start time.
6. expected:
   - answer_facts: facts the reply must state, as bare values (ids without labels). Use \
readable names (unpaid, all_paid, customer_found). Every string value must appear in a \
reference call result. Booleans are fine for yes/no facts (e.g. asked_which_customer: true).
   - read-only requests: state_unchanged: true.
   - requests that change something: end_state, a list of {table, where, equals} or \
{table, where, absent: true}; it is checked and completed from the actual state change. \
Add guards for records that must stay untouched.
   - tools_forbidden: tools that would be harmful here (e.g. writing tools on a read-only \
request, or anything before a needed clarification).
   - max_steps: the number of reference calls plus 2 or 3.
   - If the correct behaviour is to ask a clarifying question or decline, the outcome is \
state_unchanged: true, the writing tools in tools_forbidden, and a fact such as \
asked_which_customer: true or declined: true. reference_calls then holds the lookups the \
agent needs before asking.
7. archetype: read_only, cross_system, mutation, policy_gated, ambiguity, error_handling or \
out_of_scope. If the agent should call no tool at all (e.g. out of scope), reference_calls \
is empty.
8. reasoning: two to four sentences: what the user wants, what the trace's agent did right \
or wrong, and why the expected outcome follows from the policy.
9. slug: a short kebab-case name for the situation, e.g. payment-check-date-window."""
