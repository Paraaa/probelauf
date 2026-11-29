from pathlib import Path

import pytest

from probelauf import ConfigError, DrafterEndpoint, ExtractorEndpoint, find_env_file

VARS = [
    f"PROBELAUF_{kind}_{field}"
    for kind in ("DRAFTER", "EXTRACTOR")
    for field in ("MODEL", "BASE_URL", "API_KEY")
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in VARS:
        monkeypatch.delenv(var, raising=False)


def _env_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_find_env_file_takes_the_nearest(tmp_path: Path) -> None:
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    outer = _env_file(tmp_path, "X=1\n")
    assert find_env_file(nested) == outer.resolve()
    inner = _env_file(tmp_path / "a", "X=2\n")
    assert find_env_file(nested) == inner.resolve()


def test_reads_env_file_and_ignores_other_variables(tmp_path: Path) -> None:
    env = _env_file(
        tmp_path,
        "AGENT_MODEL=other\nPROBELAUF_DRAFTER_MODEL=drafter\n"
        "PROBELAUF_DRAFTER_BASE_URL=http://127.0.0.1:1234/v1\nPROBELAUF_DRAFTER_API_KEY=secret\n",
    )
    drafter = DrafterEndpoint.load(env)
    assert drafter.model == "drafter"
    assert str(drafter.base_url) == "http://127.0.0.1:1234/v1"
    assert "secret" not in repr(drafter)
    assert str(drafter.client().base_url).startswith("http://127.0.0.1:1234/v1")
    assert drafter.client().api_key == "secret"


def test_environment_wins_over_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _env_file(tmp_path, "PROBELAUF_EXTRACTOR_MODEL=from-file\n")
    monkeypatch.setenv("PROBELAUF_EXTRACTOR_MODEL", "from-env")
    assert ExtractorEndpoint.load(env).model == "from-env"


def test_missing_model(tmp_path: Path) -> None:
    env = _env_file(tmp_path, "PROBELAUF_DRAFTER_MODEL=\nPROBELAUF_DRAFTER_API_KEY=k\n")
    assert DrafterEndpoint.find(env) is None
    assert DrafterEndpoint.find(None) is None
    with pytest.raises(ConfigError, match="drafting needs a model: set PROBELAUF_DRAFTER_MODEL"):
        DrafterEndpoint.load(env)


def test_without_api_key_a_placeholder_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROBELAUF_EXTRACTOR_MODEL", "m")
    assert ExtractorEndpoint.load(None).client().api_key == "unused"


def test_invalid_setting_names_the_variable(tmp_path: Path) -> None:
    env = _env_file(tmp_path, "PROBELAUF_EXTRACTOR_BASE_URL=not a url\n")
    with pytest.raises(ConfigError, match=r"^PROBELAUF_EXTRACTOR_BASE_URL: .*URL"):
        ExtractorEndpoint.find(env)
