"""Model settings: which model does each of Probelauf's own jobs, from ``probelauf.toml``.

Three roles use a model: the fact extractor, the scenario drafter and the optimizer. Each has a
``[models.<role>]`` table in ``probelauf.toml``. By default every role runs on the user's
installed Claude Code. An OpenAI-compatible endpoint works instead (``backend = "openai"``).
Only API keys stay out of the project file: ``api_key_env`` names an environment variable,
read from the environment or the nearest ``.env`` file. The ``.env`` file is only read, never
loaded into ``os.environ``, so the system under test reads its own settings.
"""

import os
from pathlib import Path
from typing import Literal, Self

from dotenv import dotenv_values
from openai import OpenAI
from pydantic import HttpUrl, model_validator

from probelauf._model import Model
from probelauf.constants import CLAUDE_CODE_DEFAULT_MODEL, CLAUDE_CODE_EXTRACTOR_MODEL
from probelauf.project.constants import ENV_FILE
from probelauf.project.exceptions import ConfigError

Backend = Literal["claude-code", "openai"]
"""Where a model runs: the user's installed Claude Code, or an OpenAI-compatible endpoint."""


def find_env_file(directory: Path) -> Path | None:
    """Find the nearest ``.env`` file in ``directory`` or one of its parents.

    Args:
        directory (Path): Where to start, usually the directory that holds ``.probelauf``.

    Returns:
        Path | None: The file, or ``None`` if there is none up to the filesystem root.
    """
    directory = directory.resolve()
    for candidate in (directory, *directory.parents):
        if (candidate / ENV_FILE).is_file():
            return candidate / ENV_FILE
    return None


class ModelSettings(Model):
    """The model of one role, a ``[models.<role>]`` table in ``probelauf.toml``.

    Attributes:
        backend (Backend): ``"claude-code"`` (default) runs the user's ``claude`` headless,
            ``"openai"`` calls an OpenAI-compatible endpoint.
        model (str | None): Model name. For ``claude-code`` an alias such as ``"haiku"``,
            default :data:`~probelauf.constants.CLAUDE_CODE_DEFAULT_MODEL`. Required for
            ``openai``.
        base_url (HttpUrl | None): Endpoint for ``openai``. ``None`` uses OpenAI's.
        api_key_env (str | None): Name of the environment variable that holds the API key,
            for ``openai``. ``None`` sends a placeholder, which local servers accept.
    """

    backend: Backend = "claude-code"
    model: str | None = None
    base_url: HttpUrl | None = None
    api_key_env: str | None = None

    @model_validator(mode="after")
    def _openai_needs_a_model(self) -> Self:
        """Require a model name for an endpoint."""
        if self.backend == "openai" and not self.model:
            raise ValueError('backend = "openai" needs a model')
        return self

    @property
    def model_name(self) -> str:
        """str: The model to ask, with the Claude Code default filled in."""
        return self.model or CLAUDE_CODE_DEFAULT_MODEL

    def api_key(self, env_file: Path | None) -> str | None:
        """Read the API key from the variable named by :attr:`api_key_env`.

        Args:
            env_file (Path | None): ``.env`` file to read if the variable isn't in the
                environment, see :func:`find_env_file`.

        Returns:
            str | None: The key, ``None`` if no variable is named.

        Raises:
            ConfigError: The named variable is set neither in the environment nor in the file.
        """
        if self.api_key_env is None:
            return None
        value = os.environ.get(self.api_key_env)
        if not value and env_file is not None:
            value = dotenv_values(env_file).get(self.api_key_env)
        if not value:
            raise ConfigError(
                f"{self.api_key_env} is not set: put the API key in the environment or in .env"
            )
        return value

    def client(self, env_file: Path | None) -> OpenAI:
        """Create an API client for an ``openai`` backend.

        Args:
            env_file (Path | None): Where to look for the API key, see :meth:`api_key`.

        Returns:
            OpenAI: The client. Without an API key it sends a placeholder, for local servers.

        Raises:
            ConfigError: The named API key variable isn't set.
        """
        return OpenAI(
            base_url=str(self.base_url) if self.base_url else None,
            api_key=self.api_key(env_file) or "unused",
        )


class ModelsSettings(Model):
    """The ``[models]`` section of ``probelauf.toml``: one :class:`ModelSettings` per role.

    Attributes:
        extractor (ModelSettings): Reads facts out of the agent's replies. Without a
            ``[models.extractor]`` table, Claude Code with
            :data:`~probelauf.constants.CLAUDE_CODE_EXTRACTOR_MODEL`.
        drafter (ModelSettings): Drafts scenarios from traces.
        optimizer (ModelSettings): Proposes new prompts.
    """

    extractor: ModelSettings = ModelSettings(model=CLAUDE_CODE_EXTRACTOR_MODEL)
    drafter: ModelSettings = ModelSettings()
    optimizer: ModelSettings = ModelSettings()
