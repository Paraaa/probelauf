"""Model endpoint settings, read from environment variables and a ``.env`` file.

Each endpoint has its own prefix: ``PROBELAUF_EXTRACTOR_`` for the fact extractor,
``PROBELAUF_DRAFTER_`` for the scenario drafter and ``PROBELAUF_OPTIMIZER_`` for the optimizer,
each with ``MODEL``, ``BASE_URL`` and ``API_KEY``. Drafter and optimizer can instead
use the user's Claude Code: ``<prefix>BACKEND=claude-code``. A variable in the environment wins
over the same one in ``.env``; an empty value counts as unset. The ``.env`` file is only read,
never loaded into ``os.environ``, so the system under test reads its own settings.
"""

from pathlib import Path
from typing import Any, ClassVar, Literal, Self, cast

from openai import OpenAI
from pydantic import HttpUrl, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from probelauf.constants import CLAUDE_CODE_DEFAULT_MODEL
from probelauf.project.constants import ENV_FILE
from probelauf.project.exceptions import ConfigError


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


class ModelEndpoint(BaseSettings):
    """An OpenAI-compatible model endpoint: ``<prefix>MODEL``, ``_BASE_URL`` and ``_API_KEY``.

    A pydantic-settings model rather than a :class:`~probelauf._model.Model`, because its
    values come from the environment. Subclasses set ``env_prefix`` and :attr:`purpose`.

    Attributes:
        purpose (str): What the endpoint is for, named in errors, e.g. ``"drafting"``.
        model (str): Model name.
        base_url (HttpUrl | None): Endpoint URL. ``None`` uses the OpenAI default.
        api_key (SecretStr | None): API key. Any value works for local servers.
    """

    model_config = SettingsConfigDict(extra="ignore", frozen=True, env_ignore_empty=True)

    purpose: ClassVar[str] = "this endpoint"

    model: str
    base_url: HttpUrl | None = None
    api_key: SecretStr | None = None

    @classmethod
    def env_var(cls, field: str) -> str:
        """Return the environment variable of a field.

        Args:
            field (str): Field name, e.g. ``"model"``.

        Returns:
            str: The variable, e.g. ``"PROBELAUF_DRAFTER_MODEL"``.
        """
        return f"{cls.model_config.get('env_prefix', '')}{field}".upper()

    @classmethod
    def find(cls, env_file: Path | None) -> Self | None:
        """Read the settings, or return ``None`` if the model isn't set.

        Args:
            env_file (Path | None): ``.env`` file to read besides the environment, see
                :func:`find_env_file`.

        Returns:
            Self | None: The settings, ``None`` if ``<prefix>MODEL`` is unset or empty.

        Raises:
            ConfigError: A setting is invalid. The message names the variable.
        """
        try:
            return cls(_env_file=env_file)
        except ValidationError as e:
            invalid = [err for err in e.errors() if err["type"] != "missing"]
            if not invalid:
                return None
            err = invalid[0]
            raise ConfigError(f"{cls.env_var(str(err['loc'][0]))}: {err['msg']}") from None

    @classmethod
    def load(cls, env_file: Path | None) -> Self:
        """Read the settings; the model must be set.

        Args:
            env_file (Path | None): ``.env`` file to read besides the environment, see
                :func:`find_env_file`.

        Returns:
            Self: The settings.

        Raises:
            ConfigError: ``<prefix>MODEL`` is unset, or a setting is invalid. The message
                names the variable.
        """
        settings = cls.find(env_file)
        if settings is None:
            raise ConfigError(
                f"{cls.purpose} needs a model: set {cls.env_var('model')} "
                f"(and {cls.env_var('base_url')}, {cls.env_var('api_key')} if needed) "
                "in the environment or in .env"
            )
        return settings

    def client(self) -> OpenAI:
        """Create an API client for this endpoint.

        Returns:
            OpenAI: The client. Without an API key it sends a placeholder, for local servers.
        """
        return OpenAI(
            base_url=str(self.base_url) if self.base_url else None,
            api_key=self.api_key.get_secret_value() if self.api_key else "unused",
        )


class ExtractorEndpoint(ModelEndpoint):
    """The fact extractor, from ``PROBELAUF_EXTRACTOR_*``. Needed for ``answer_facts``."""

    model_config = SettingsConfigDict(env_prefix="PROBELAUF_EXTRACTOR_")

    purpose: ClassVar[str] = "fact extraction (scenarios with answer_facts)"


Backend = Literal["openai", "claude-code"]
"""Where a model runs: an OpenAI-compatible endpoint, or the user's installed Claude Code."""


class BackendEndpoint(ModelEndpoint):
    """An endpoint that can also run on the user's Claude Code: ``<prefix>BACKEND``.

    Attributes:
        backend (Backend): ``"openai"`` (default) for an OpenAI-compatible endpoint, or
            ``"claude-code"`` to run the user's ``claude`` headless. With ``claude-code``,
            ``MODEL`` is a Claude Code model alias or name and defaults to
            :data:`~probelauf.constants.CLAUDE_CODE_DEFAULT_MODEL`; ``BASE_URL`` and
            ``API_KEY`` are ignored.
    """

    backend: Backend = "openai"

    @model_validator(mode="before")
    @classmethod
    def _default_claude_model(cls, data: Any) -> Any:
        """Use the default model for ``claude-code`` when none is set."""
        if isinstance(data, dict) and data.get("backend") == "claude-code":
            return {"model": CLAUDE_CODE_DEFAULT_MODEL} | cast(dict[str, Any], data)
        return data


class DrafterEndpoint(BackendEndpoint):
    """The scenario drafter, from ``PROBELAUF_DRAFTER_*``. Needed for ``probelauf draft``."""

    model_config = SettingsConfigDict(env_prefix="PROBELAUF_DRAFTER_")

    purpose: ClassVar[str] = "drafting"


class OptimizerEndpoint(BackendEndpoint):
    """The built-in optimizer, from ``PROBELAUF_OPTIMIZER_*``. Needed for ``probelauf optimize``."""

    model_config = SettingsConfigDict(env_prefix="PROBELAUF_OPTIMIZER_")

    purpose: ClassVar[str] = "optimizing prompts"
