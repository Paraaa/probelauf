"""The optimizer interface, and the built-in optimizer that asks a model to rewrite the prompts.

An :class:`Optimizer` proposes the next prompts from the best ones so far, how they did on
the training set, and the earlier rounds. :func:`~probelauf.optimizing.optimize.optimize`
measures each proposal and decides whether it's kept. An optimizer never sees the test set.
"""

from pathlib import Path
from typing import Any, Protocol, Self, runtime_checkable

from pydantic import ValidationError

from probelauf._model import Model
from probelauf._text import shorten, to_json
from probelauf.core.adapters import ToolSpec
from probelauf.llm import ChatMessage, completer_from_settings
from probelauf.optimizing.constants import (
    MAX_FAILURES_SHOWN,
    MAX_PROPOSAL_RETRIES,
    MAX_REPLY_CHARS,
    MAX_RESULT_CHARS,
    OPTIMIZER_SYSTEM_PROMPT,
)
from probelauf.optimizing.evaluate import AttemptFeedback, Evaluation
from probelauf.optimizing.exceptions import ProposalError
from probelauf.optimizing.prompts import Prompts
from probelauf.project.config import Project, import_factory
from probelauf.project.exceptions import ConfigError
from probelauf.project.settings import ModelSettings


class RoundResult(Model):
    """A finished round, as optimizers see the history.

    Attributes:
        round (int): 1-based round number.
        prompts (Prompts | None): The candidate, ``None`` if the proposal was unusable.
        analysis (str | None): What the optimizer said about its proposal, if anything.
        success_rate (float | None): The candidate's success rate on the training set.
        accepted (bool): The candidate became the new best.
        reason (str): Why it was kept or not.
    """

    round: int
    prompts: Prompts | None = None
    analysis: str | None = None
    success_rate: float | None = None
    accepted: bool
    reason: str


class Proposal(Model):
    """An optimizer's answer: new prompts and, optionally, why.

    Attributes:
        prompts (Prompts): The complete new prompts.
        analysis (str | None): What the optimizer found, shown in the report.
    """

    prompts: Prompts
    analysis: str | None = None


@runtime_checkable
class Optimizer(Protocol):
    """Proposes prompts. Implement :meth:`propose`; name a factory in ``[optimize] optimizer``."""

    @property
    def name(self) -> str:
        """str: What proposes, recorded in the report, e.g. a model name."""
        ...

    def propose(
        self,
        best: Evaluation,
        history: list[RoundResult],
        tools: list[ToolSpec],
    ) -> Proposal:
        """Propose the prompts to try next.

        Args:
            best (Evaluation): The best prompts so far (``best.prompts``), measured on the
                training set, with every failed attempt.
            history (list[RoundResult]): The earlier rounds, oldest first.
            tools (list[ToolSpec]): The tools with the server's descriptions and input
                schemas. Empty if the environment can't describe them; then only the system
                prompt may change.

        Returns:
            Proposal: The complete prompts, every tool included. A tool whose description
            should stay keeps the one from ``best.prompts``.

        Raises:
            ProposalError: No usable proposal; the round is skipped.
            LlmError: The model server failed.
        """
        ...


class OptimizerModel(Protocol):
    """The model behind :class:`LlmOptimizer`, e.g. :class:`~probelauf.llm.JsonCompleter`."""

    @property
    def model(self) -> str:
        """str: Model name."""
        ...

    def complete(self, messages: list[ChatMessage], schema: dict[str, Any]) -> str:
        """Return the reply to ``messages``, a JSON object matching ``schema``.

        Args:
            messages (list[ChatMessage]): Chat messages.
            schema (dict[str, Any]): JSON schema of the reply.

        Returns:
            str: The reply text.
        """
        ...


class _Reply(Model):
    analysis: str = ""
    system_prompt: str
    tool_descriptions: dict[str, str] = {}


class LlmOptimizer:
    """Ask a model to rewrite the prompts after reading the failed attempts.

    Reflection on failures, as in GEPA, with one candidate per round.
    """

    def __init__(self, model: OptimizerModel) -> None:
        """Create an optimizer.

        Args:
            model (OptimizerModel): The model, e.g. a :class:`~probelauf.llm.JsonCompleter`.
        """
        self._model = model

    @classmethod
    def from_settings(cls, settings: ModelSettings, env_file: Path | None = None) -> Self:
        """Configure from ``[models.optimizer]`` in ``probelauf.toml``.

        Args:
            settings (ModelSettings): Usually ``project.models.optimizer``.
            env_file (Path | None): Where to look for the API key of an ``openai`` backend.

        Returns:
            LlmOptimizer: The optimizer.

        Raises:
            ConfigError: The named API key variable isn't set.
        """
        return cls(completer_from_settings(settings, env_file, schema_name="prompts"))

    @property
    def name(self) -> str:
        """str: The model name."""
        return self._model.model

    def propose(
        self,
        best: Evaluation,
        history: list[RoundResult],
        tools: list[ToolSpec],
    ) -> Proposal:
        """Ask the model for new prompts, retrying once with the error after an invalid reply.

        Args:
            best (Evaluation): The best prompts so far, measured on the training set.
            history (list[RoundResult]): The earlier rounds.
            tools (list[ToolSpec]): The tools with the server's descriptions.

        Returns:
            Proposal: The new prompts; descriptions the model didn't change stay as they were.

        Raises:
            ProposalError: The model's reply isn't valid, also after the retry.
            LlmError: The model server failed.
        """
        messages = [
            ChatMessage(role="system", content=OPTIMIZER_SYSTEM_PROMPT),
            ChatMessage(role="user", content=build_request(best, history, tools)),
        ]
        schema = _Reply.model_json_schema()
        error = ""
        for _ in range(MAX_PROPOSAL_RETRIES + 1):
            reply = self._model.complete(messages, schema)
            try:
                parsed = _Reply.model_validate_json(reply)
                prompts = Prompts(
                    system_prompt=parsed.system_prompt,
                    tool_descriptions=best.prompts.tool_descriptions | parsed.tool_descriptions,
                )
                return Proposal(prompts=prompts, analysis=parsed.analysis or None)
            except ValidationError as e:
                error = _short(e)
            messages += [
                ChatMessage(role="assistant", content=reply),
                ChatMessage(
                    role="user",
                    content=f"That reply is invalid: {error}\n\nReply with the complete JSON "
                    "object again.",
                ),
            ]
        raise ProposalError(f"no valid proposal from {self.name}: {error}")


def build_request(best: Evaluation, history: list[RoundResult], tools: list[ToolSpec]) -> str:
    """Write the user message for the optimizer model.

    Args:
        best (Evaluation): The best prompts so far, measured on the training set.
        history (list[RoundResult]): The earlier rounds.
        tools (list[ToolSpec]): The tools with the server's descriptions.

    Returns:
        str: The prompts, the results, the failed attempts and the earlier rounds.
    """
    prompts = best.prompts
    parts = ["## Current system prompt", "", prompts.system_prompt, "", "## Tools", ""]
    if tools:
        for t in tools:
            kind = {True: "reads only", False: "changes data", None: ""}[t.read_only]
            parts.append(f"### {t.name}{f' ({kind})' if kind else ''}")
            parts.append(prompts.tool_descriptions.get(t.name, t.description))
            parts.append(f"Arguments: {to_json(t.input_schema.get('properties', {}))}")
            parts.append("")
    else:
        parts += ["(The tool descriptions can't be changed; change only the system prompt.)", ""]
    m = best.metrics
    rate = "–" if m.success_rate is None else f"{m.success_rate:.0%}"
    parts += [
        "## Results",
        "",
        f"{m.results} attempts, {rate} passed, {m.errors} errors.",
        "",
    ]
    shown = pick_failures(best.failures, MAX_FAILURES_SHOWN)
    if shown:
        more = len(best.failures) - len(shown)
        title = f"## Failed attempts ({len(shown)} shown, {more} more)" if more else ""
        parts += [title or "## Failed attempts", ""]
        for f in shown:
            parts += [_render_failure(f), ""]
    if history:
        parts += ["## Earlier rounds", ""]
        for r in history:
            rate = "–" if r.success_rate is None else f"{r.success_rate:.0%}"
            note = f" Analysis: {r.analysis}" if r.analysis else ""
            kept = "kept" if r.accepted else "not kept"
            parts.append(f"- Round {r.round}: {rate}, {kept} ({r.reason}).{note}")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def pick_failures(failures: list[AttemptFeedback], limit: int) -> list[AttemptFeedback]:
    """Choose which failed attempts to show: one per scenario first, then the rest.

    Errors come last, since they say little about the prompts.

    Args:
        failures (list[AttemptFeedback]): All failed attempts.
        limit (int): How many to show at most.

    Returns:
        list[AttemptFeedback]: At most ``limit`` attempts.
    """
    fails = sorted((f for f in failures if f.status != "error"), key=lambda f: f.repeat)
    errors = [f for f in failures if f.status == "error"]
    firsts: list[AttemptFeedback] = []
    rest: list[AttemptFeedback] = []
    seen: set[str] = set()
    for f in fails:
        (rest if f.scenario_id in seen else firsts).append(f)
        seen.add(f.scenario_id)
    return (firsts + rest + errors)[:limit]


def _render_failure(f: AttemptFeedback) -> str:
    """One failed attempt as Markdown, without the scenario id."""
    lines = ["### Attempt", "", f"User: {f.message}"]
    if f.history:
        lines.append(f"(after {f.history} earlier message(s) in the conversation)")
    for c in f.tool_calls:
        outcome = f"error: {c.error}" if c.error else shorten(to_json(c.result), MAX_RESULT_CHARS)
        lines.append(f"Call: {c.name}({to_json(c.args)}) → {outcome}")
    if f.reply is not None:
        lines.append(f"Reply: {shorten(f.reply, MAX_REPLY_CHARS)}")
    if f.error:
        lines.append(f"Error: {f.error}")
    for c in f.failed_checks:
        lines.append(f"Failed check {c.name}: {c.detail or ''}".rstrip())
    return "\n".join(lines)


def _short(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'reply'}: {x['msg']}" for x in e.errors())


def load_optimizer(project: Project) -> Optimizer:
    """Return the project's optimizer: the factory in ``[optimize] optimizer``, or the built-in.

    Args:
        project (Project): Provides :attr:`~probelauf.project.config.OptimizeSettings.optimizer`.

    Returns:
        Optimizer: What the factory returns, or an :class:`LlmOptimizer` on
        ``[models.optimizer]``.

    Raises:
        ConfigError: The factory can't be imported or returns no :class:`Optimizer`, or the
            API key the built-in one needs isn't set.
    """
    spec = project.optimize.optimizer
    if spec is None:
        return LlmOptimizer.from_settings(project.models.optimizer, project.env_file)
    optimizer = import_factory(spec, project.root)()
    if not isinstance(optimizer, Optimizer):
        raise ConfigError(f"{spec} returned {type(optimizer).__name__}, which is no Optimizer")
    return optimizer
