from pathlib import Path

import pytest

from probelauf import (
    ClaudeCodeCompleter,
    ConfigError,
    Extractor,
    JsonCompleter,
    LlmOptimizer,
    ModelSettings,
    completer_from_settings,
    find_env_file,
    init_project,
    load_project,
)


def _project_with(tmp_path: Path, models: str) -> Path:
    project = init_project(tmp_path)
    toml = project.root / "probelauf.toml"
    text = toml.read_text()
    toml.write_text(text[: text.index("\n# The models Probelauf uses itself.")] + "\n" + models)
    return project.root


def test_find_env_file_takes_the_nearest(tmp_path: Path) -> None:
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    outer = tmp_path / ".env"
    outer.write_text("X=1\n")
    assert find_env_file(nested) == outer.resolve()
    inner = tmp_path / "a" / ".env"
    inner.write_text("X=2\n")
    assert find_env_file(nested) == inner.resolve()


def test_without_models_every_role_runs_on_claude_code(tmp_path: Path) -> None:
    models = load_project(_project_with(tmp_path, "")).models
    assert {models.extractor.backend, models.drafter.backend, models.optimizer.backend} == {
        "claude-code"
    }
    assert models.extractor.model_name == "haiku"
    assert models.drafter.model_name == "sonnet"
    assert LlmOptimizer.from_settings(models.optimizer).name == "claude-code/sonnet"


def test_init_writes_the_models(tmp_path: Path) -> None:
    models = init_project(tmp_path).models
    assert models.extractor == ModelSettings(backend="claude-code", model="haiku")
    assert models.drafter == ModelSettings(backend="claude-code", model="sonnet")


def test_an_endpoint_with_its_key_from_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MY_KEY", raising=False)
    root = _project_with(
        tmp_path,
        '[models.drafter]\nbackend = "openai"\nmodel = "gpt-x"\n'
        'base_url = "http://127.0.0.1:1234/v1"\napi_key_env = "MY_KEY"\n',
    )
    (tmp_path / ".env").write_text("MY_KEY=secret\nPROBELAUF_DRAFTER_MODEL=ignored\n")
    project = load_project(root)
    completer = completer_from_settings(project.models.drafter, project.env_file)
    assert isinstance(completer, JsonCompleter)
    assert completer.model == "gpt-x"
    assert completer.client.api_key == "secret"
    assert str(completer.client.base_url).startswith("http://127.0.0.1:1234/v1")
    assert "secret" not in repr(project.models)


def test_the_environment_wins_over_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("MY_KEY=from-file\n")
    monkeypatch.setenv("MY_KEY", "from-env")
    settings = ModelSettings(backend="openai", model="m", api_key_env="MY_KEY")
    assert settings.api_key(tmp_path / ".env") == "from-env"


def test_a_missing_key_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MY_KEY", raising=False)
    settings = ModelSettings(backend="openai", model="m", api_key_env="MY_KEY")
    with pytest.raises(ConfigError, match="MY_KEY is not set"):
        Extractor.from_settings(settings, None)


def test_without_api_key_a_placeholder_is_sent() -> None:
    settings = ModelSettings(backend="openai", model="m")
    assert settings.client(None).api_key == "unused"


def test_openai_needs_a_model(tmp_path: Path) -> None:
    root = _project_with(tmp_path, '[models.optimizer]\nbackend = "openai"\n')
    with pytest.raises(ConfigError, match="needs a model"):
        load_project(root)


def test_an_invalid_url_names_the_field(tmp_path: Path) -> None:
    root = _project_with(
        tmp_path, '[models.extractor]\nbackend = "openai"\nmodel = "m"\nbase_url = "no url"\n'
    )
    with pytest.raises(ConfigError, match=r"models\.extractor\.base_url"):
        load_project(root)


def test_claude_code_backend(tmp_path: Path) -> None:
    root = _project_with(tmp_path, '[models.drafter]\nmodel = "opus"\n')
    completer = completer_from_settings(load_project(root).models.drafter)
    assert isinstance(completer, ClaudeCodeCompleter)
    assert completer.model == "claude-code/opus"
