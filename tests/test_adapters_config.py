import sys
from pathlib import Path

import pytest
from fakes import FakeAgent, FakeEnvironment

from probelauf.core.adapters import AgentTurn, AgentUnderTest, Environment, ToolCall
from probelauf.core.scenario import load_scenario
from probelauf.project.config import (
    import_factory,
    load_agent_config,
    load_policy_config,
    load_project,
)
from probelauf.project.exceptions import ConfigError

EXAMPLE = Path(__file__).parent / "data" / "scenarios" / "example-001.yaml"

PROJECT_TOML = """
[adapters]
environment = "fakes:make_environment"
agent       = "fakes:make_agent"

[run]
k = 2
max_steps_default = 7
"""


def _project(tmp_path: Path, toml: str = PROJECT_TOML) -> Path:
    """Create ``tmp_path/.probelauf/`` with a project file and one config; return ``tmp_path``."""
    dot = tmp_path / ".probelauf"
    (dot / "configs").mkdir(parents=True)
    (dot / "probelauf.toml").write_text(toml)
    (dot / "configs" / "baseline.yaml").write_text("# comment\nmodel: m1\ndefault_reply: hello\n")
    return tmp_path


# --- protocols and fakes ---------------------------------------------------------------


def test_fakes_satisfy_protocols() -> None:
    assert isinstance(FakeEnvironment(), Environment)
    assert isinstance(FakeAgent(), AgentUnderTest)


def test_non_implementations_fail_protocols() -> None:
    assert not isinstance(object(), Environment)
    assert not isinstance(object(), AgentUnderTest)


def test_fake_env_reset_seeds_and_isolates() -> None:
    scenario = load_scenario(EXAMPLE)
    env = FakeEnvironment()
    env.reset(scenario)
    env.tables["invoices"][0]["status"] = "changed"
    assert scenario.fixtures["invoices"][0]["status"] == "paid"
    env.reset(scenario)
    assert env.snapshot() == scenario.fixtures
    assert env.clock == scenario.clock


def test_fake_agent_script_can_mutate_env() -> None:
    env = FakeEnvironment()
    env.tables = {"t": [{"id": 1, "v": "a"}]}

    def act(e: FakeEnvironment) -> AgentTurn:
        e.tables["t"][0]["v"] = "b"
        return AgentTurn("done", [ToolCall(name="update", args={"id": 1}, result={"ok": True})])

    agent = FakeAgent({"do it": act, "hi": AgentTurn("hello")}, env=env)
    turn = agent.send("do it", env.mcp_servers(), max_steps=5, history=[])
    assert turn.steps == 1 and env.tables["t"][0]["v"] == "b"
    assert agent.send("hi", [], 5, []).reply == "hello"
    assert agent.send("unknown", [], 5, []).reply == "I don't know."
    assert agent.received[0] == ("do it", 5)


# --- import_factory ----------------------------------------------------------------------


def test_import_factory_ok() -> None:
    assert import_factory("fakes:make_environment")() is not None


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        ("fakes.make_environment", "expected 'module:function'"),
        ("fakes:", "expected 'module:function'"),
        (":make_environment", "expected 'module:function'"),
        ("no_such_module_xyz:f", "cannot import module"),
        ("fakes:missing", "has no attribute"),
        ("fakes:NOT_CALLABLE", "not callable"),
    ],
)
def test_import_factory_errors(spec: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        import_factory(spec)


def test_import_factory_uses_project_root(tmp_path: Path) -> None:
    (tmp_path / "local_adapter_xyz.py").write_text("def make():\n    return 'local'\n")
    assert import_factory("local_adapter_xyz:make", tmp_path)() == "local"


def test_import_factory_finds_a_package_in_the_project_folder(tmp_path: Path) -> None:
    package = tmp_path / "local_system_xyz"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "adapter.py").write_text("def make():\n    return 'package'\n")
    (tmp_path / ".probelauf").mkdir()
    assert import_factory("local_system_xyz.adapter:make", tmp_path / ".probelauf")() == "package"


# --- load_project ------------------------------------------------------------------------


def test_load_project(tmp_path: Path) -> None:
    project = load_project(_project(tmp_path))
    dot = tmp_path.resolve() / ".probelauf"
    assert project.root == dot
    assert project.k == 2
    assert project.max_steps_default == 7
    assert project.scenarios_dir == dot / "scenarios"
    assert project.configs_dir == dot / "configs"
    assert isinstance(project.make_environment(), FakeEnvironment)


def test_load_project_from_dot_dir_or_file(tmp_path: Path) -> None:
    dot = _project(tmp_path).resolve() / ".probelauf"
    assert load_project(dot).root == dot
    assert load_project(dot / "probelauf.toml").root == dot


def test_load_project_searches_parent_directories(tmp_path: Path) -> None:
    nested = _project(tmp_path) / "src" / "deep"
    nested.mkdir(parents=True)
    assert load_project(nested).root == tmp_path.resolve() / ".probelauf"


def test_load_project_ignores_a_bare_probelauf_toml(tmp_path: Path) -> None:
    (tmp_path / "probelauf.toml").write_text(PROJECT_TOML)
    with pytest.raises(ConfigError, match=r"no \.probelauf/probelauf\.toml"):
        load_project(tmp_path)


def test_load_project_defaults(tmp_path: Path) -> None:
    toml = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    project = load_project(_project(tmp_path, toml))
    assert project.k == 3 and project.max_steps_default == 10


@pytest.mark.parametrize(
    ("toml", "match"),
    [
        ("[adapters]\nenvironment = 'fakes:make_environment'\n", "agent"),
        ("[adapters\n", "probelauf.toml"),
        (PROJECT_TOML + "unknown = 1\n", "Extra inputs"),
        (PROJECT_TOML.replace("k = 2", "k = 0"), "greater than or equal"),
    ],
)
def test_load_project_errors(tmp_path: Path, toml: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        load_project(_project(tmp_path, toml))


def test_load_project_missing(tmp_path: Path) -> None:
    with pytest.raises(
        ConfigError, match=r"no \.probelauf/probelauf\.toml found .* or its parents"
    ):
        load_project(tmp_path)


def test_make_agent_validates_protocol(tmp_path: Path) -> None:
    project = load_project(
        _project(tmp_path, PROJECT_TOML.replace("fakes:make_agent", "fakes:not_an_agent"))
    )
    with pytest.raises(ConfigError, match="does not implement AgentUnderTest"):
        project.make_agent(load_agent_config(project, "baseline"))


# --- agent configs -----------------------------------------------------------------------


def test_load_agent_config_and_make_agent(tmp_path: Path) -> None:
    project = load_project(_project(tmp_path))
    config = load_agent_config(project, "baseline")
    assert config.name == "baseline"
    assert config.data == {"model": "m1", "default_reply": "hello"}
    assert len(config.sha256) == 64
    agent = project.make_agent(config)
    assert agent.send("anything", [], 3, []).reply == "hello"


def test_config_hash_ignores_formatting_but_not_values(tmp_path: Path) -> None:
    project = load_project(_project(tmp_path))
    base = load_agent_config(project, "baseline").sha256
    (project.configs_dir / "reordered.yaml").write_text("default_reply: hello\nmodel: m1\n")
    (project.configs_dir / "changed.yml").write_text("model: m2\ndefault_reply: hello\n")
    assert load_agent_config(project, "reordered").sha256 == base
    assert load_agent_config(project, "changed").sha256 != base


@pytest.mark.parametrize(
    ("name", "content", "match"),
    [
        ("missing", None, "not found"),
        ("../etc", None, "invalid config name"),
        ("listy", "- a\n- b\n", "mapping"),
        ("broken", "a: [\n", "broken.yaml"),
    ],
)
def test_load_agent_config_errors(
    tmp_path: Path, name: str, content: str | None, match: str
) -> None:
    project = load_project(_project(tmp_path))
    if content is not None:
        (project.configs_dir / f"{name}.yaml").write_text(content)
    with pytest.raises(ConfigError, match=match):
        load_agent_config(project, name)


def test_draft_settings_and_policy_config(tmp_path: Path) -> None:
    dot = tmp_path / ".probelauf"
    (dot / "configs").mkdir(parents=True)
    (dot / "configs" / "baseline.yaml").write_text("system_prompt: Ask when ambiguous.\n")
    adapters = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    (dot / "probelauf.toml").write_text(adapters)

    project = load_project(tmp_path)
    assert project.draft.drafts_dir == dot / "drafts"
    assert (project.draft.max_retries, project.draft.validation_k) == (2, 1)
    with pytest.raises(ConfigError, match="drafting needs a policy"):
        load_policy_config(project)

    (dot / "probelauf.toml").write_text(adapters + '[draft]\npolicy_config = "baseline"\n')
    policy = load_policy_config(load_project(tmp_path))
    assert policy.data == {"system_prompt": "Ask when ambiguous."}


def test_import_factory_restores_sys_path(tmp_path: Path) -> None:
    (tmp_path / "local_adapter_restore.py").write_text("def make():\n    return 'local'\n")
    before = list(sys.path)

    assert import_factory("local_adapter_restore:make", tmp_path)() == "local"
    with pytest.raises(ConfigError, match="cannot import module"):
        import_factory("missing_adapter_xyz:make", tmp_path)

    assert sys.path == before


def test_import_factory_takes_each_projects_own_module_of_the_same_name(tmp_path: Path) -> None:
    for name in ("one", "two"):
        root = tmp_path / name / ".probelauf"
        root.mkdir(parents=True)
        (root / "same_name_adapter.py").write_text(f"def make():\n    return {name!r}\n")
    try:
        assert import_factory("same_name_adapter:make", tmp_path / "one" / ".probelauf")() == "one"
        assert import_factory("same_name_adapter:make", tmp_path / "two" / ".probelauf")() == "two"
    finally:
        sys.modules.pop("same_name_adapter", None)


def test_import_factory_keeps_a_module_that_is_already_the_right_one(tmp_path: Path) -> None:
    (tmp_path / "kept_adapter_xyz.py").write_text("def make():\n    return object()\n")
    try:
        first = import_factory("kept_adapter_xyz:make", tmp_path)
        assert import_factory("kept_adapter_xyz:make", tmp_path) is first
    finally:
        sys.modules.pop("kept_adapter_xyz", None)
