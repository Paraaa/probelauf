"""Output models of the commands whose result is a short confirmation.

The other commands print a model of their stage, e.g.
:class:`~probelauf.comparing.reports.CompareReport` or
:class:`~probelauf.project.validate.ProjectValidation`.
"""

from pathlib import Path

from probelauf._model import Model


class InitReport(Model):
    """What ``probelauf init`` created.

    Attributes:
        root (Path): The project's ``.probelauf/`` folder, or for an example the folder it
            was copied into.
        example (str | None): The bundled example that was copied, if any.
        files (list[Path]): The project or example files written; empty if only the skills
            were installed into an existing project.
        skills (list[Path]): The skill files written to ``.claude/skills/``, with ``--skills``.
        next_steps (list[str]): What to do next, in order.
    """

    root: Path
    example: str | None = None
    files: list[Path]
    skills: list[Path] = []
    next_steps: list[str]


class ApproveReport(Model):
    """A draft that ``probelauf approve`` moved to ``scenarios/``.

    Attributes:
        draft_id (str): The draft, now a scenario.
        scenario (Path): Where the scenario file is now.
    """

    draft_id: str
    scenario: Path


class RejectReport(Model):
    """A draft that ``probelauf reject`` deleted.

    Attributes:
        draft_id (str): The deleted draft.
        reason (str): The recorded reason.
        redraft (bool): Its trace is drafted again on the next ``probelauf draft``.
    """

    draft_id: str
    reason: str
    redraft: bool
