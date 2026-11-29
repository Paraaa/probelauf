import importlib
import inspect
import pkgutil
import re
from pathlib import Path

import pytest

import probelauf

ROOT = Path(__file__).parent.parent


def _modules() -> list[str]:
    return [m.name for m in pkgutil.walk_packages(probelauf.__path__, "probelauf.")]


def test_all_is_unique_and_importable() -> None:
    assert len(probelauf.__all__) == len(set(probelauf.__all__))
    missing = [name for name in probelauf.__all__ if not hasattr(probelauf, name)]
    assert missing == []


def test_every_public_class_and_function_has_a_docstring() -> None:
    undocumented = [
        name
        for name in probelauf.__all__
        if (inspect.isclass(obj := getattr(probelauf, name)) or inspect.isfunction(obj))
        and not (obj.__doc__ or "").strip()
    ]
    assert undocumented == []


@pytest.mark.parametrize("name", _modules())
def test_every_module_has_a_docstring(name: str) -> None:
    assert (importlib.import_module(name).__doc__ or "").strip(), name


def test_examples_import_only_the_public_api() -> None:
    private = re.compile(r"^\s*(from|import) probelauf\.", re.MULTILINE)
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "examples").rglob("*.py")
        if ".venv" not in path.parts and private.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_every_error_is_a_probelauf_error_from_an_exceptions_module() -> None:
    errors = [
        obj
        for name in probelauf.__all__
        if inspect.isclass(obj := getattr(probelauf, name)) and issubclass(obj, Exception)
    ]
    assert len(errors) > 10
    assert [e.__name__ for e in errors if not issubclass(e, probelauf.ProbelaufError)] == []
    assert [e.__name__ for e in errors if not e.__module__.endswith(".exceptions")] == []


def test_attempt_errors_map_to_an_error_status() -> None:
    errors: list[type[probelauf.AttemptError]] = [probelauf.ResetError, probelauf.SnapshotError]
    errors += [probelauf.AgentError, probelauf.GradingError]
    statuses = {e.__name__: e.status for e in errors}
    assert statuses == {
        "ResetError": "env_error",
        "SnapshotError": "env_error",
        "AgentError": "harness_error",
        "GradingError": "harness_error",
    }
