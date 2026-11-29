"""Property tests for the project stage: the results store and names."""

import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from strategies import scenario_ids, statuses

from probelauf import (
    AgentConfig,
    Check,
    ConfigError,
    Project,
    Result,
    RunWriter,
    StoreError,
    Transcript,
    Usage,
    load_agent_config,
    load_project,
    load_run,
    release,
)
from probelauf.project.constants import NAME_PATTERN

TOML = '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
CONFIG = AgentConfig(name="baseline", data={}, sha256="abc")


@contextmanager
def _project() -> Generator[Project]:
    with tempfile.TemporaryDirectory() as tmp:
        dot = Path(tmp) / ".probelauf"
        (dot / "scenarios").mkdir(parents=True)
        (dot / "configs").mkdir()
        (dot / "probelauf.toml").write_text(TOML)
        yield load_project(Path(tmp))


checks = st.builds(
    Check,
    name=st.text(min_size=1, max_size=20),
    passed=st.booleans(),
    detail=st.none() | st.text(max_size=40),
)
usages = st.builds(
    Usage,
    input_tokens=st.integers(0, 10**7),
    output_tokens=st.integers(0, 10**7),
    model_calls=st.integers(0, 100),
    model=st.none() | st.text(max_size=20),
    cost=st.none() | st.floats(0, 1e3, allow_nan=False),
)


@st.composite
def results(draw: st.DrawFn) -> list[Result]:
    """Results of distinct (scenario, repeat) pairs, as a run writes them."""
    keys = draw(st.lists(st.tuples(scenario_ids, st.integers(1, 5)), unique=True, max_size=6))
    out: list[Result] = []
    for sid, repeat in keys:
        status = draw(statuses)
        out.append(
            Result(
                scenario_id=sid,
                scenario_version=draw(st.integers(1, 100)),
                repeat=repeat,
                status=status,
                checks=draw(st.lists(checks, max_size=3)) if status != "error" else [],
                error=draw(st.text(min_size=1, max_size=40)) if status == "error" else None,
                error_type=draw(st.sampled_from(["AgentError", "ResetError"]))
                if status == "error"
                else None,
                duration_s=draw(st.floats(0, 1e4, allow_nan=False)),
                steps=draw(st.none() | st.integers(0, 50)),
                usage=draw(st.none() | usages),
            )
        )
    return out


@given(results())
def test_results_written_and_read_are_the_same(written: list[Result]) -> None:
    with _project() as project:
        with RunWriter(project.runs_dir, "v1", CONFIG, environment_version="e", k=5) as writer:
            for r in written:
                writer.write(
                    r, Transcript(scenario_id=r.scenario_id, repeat=r.repeat, opening_message="Hi")
                )
        assert load_run(project, writer.run_id).results == written


invalid_names = st.text(max_size=12).filter(lambda name: not NAME_PATTERN.fullmatch(name))


@given(invalid_names)
@example("v1\n")
def test_invalid_benchmark_names_are_always_rejected(name: str) -> None:
    with _project() as project, pytest.raises(StoreError, match="invalid benchmark"):
        release(project, name, env_version="e")


@given(invalid_names)
@example("baseline\n")
def test_invalid_config_names_are_always_rejected(name: str) -> None:
    with _project() as project, pytest.raises(ConfigError):
        load_agent_config(project, name)
