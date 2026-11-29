import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from probelauf.core.exceptions import ScenarioError
from probelauf.core.scenario import (
    Scenario,
    content_hash,
    dump_scenario,
    load_scenario,
    load_scenarios,
    read_scenarios,
)

DATA = Path(__file__).parent / "data" / "scenarios"
EXAMPLE = DATA / "example-001.yaml"


def _raw() -> dict[str, Any]:
    return yaml.safe_load(EXAMPLE.read_text())


def _write(tmp_path: Path, data: dict[str, Any], name: str = "s.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_example_loads() -> None:
    s = load_scenario(EXAMPLE)
    assert s.id == "invoice-payment-check-001"
    assert s.clock.tzinfo is not None
    assert s.expected.answer_facts == {"unpaid": ["INV-1043"], "all_paid": False}
    assert s.expected.tools_forbidden == ["send_reminder"]


def test_fixture_dates_stay_strings() -> None:
    s = load_scenario(EXAMPLE)
    assert s.fixtures["invoices"][0]["date"] == "2026-07-20"


def test_fact_types_are_preserved() -> None:
    data = _raw()
    data["expected"]["answer_facts"] = {"b": True, "i": 3, "f": 1240.5, "s": "x", "n": [1, 2.5]}
    facts = Scenario.model_validate(data).expected.answer_facts
    assert facts is not None
    assert facts == {"b": True, "i": 3, "f": 1240.5, "s": "x", "n": [1, 2.5]}
    assert type(facts["b"]) is bool
    assert type(facts["i"]) is int


@pytest.mark.parametrize(
    "path",
    [
        ("extra_top",),
        ("user", "persona"),
        ("expected", "rubric"),
    ],
)
def test_unknown_fields_rejected(tmp_path: Path, path: tuple[str, ...]) -> None:
    data = _raw()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = "x"
    with pytest.raises(ScenarioError, match="Extra inputs"):
        load_scenario(_write(tmp_path, data))


def test_naive_clock_rejected(tmp_path: Path) -> None:
    data = _raw()
    data["clock"] = "2026-10-14T09:30:00"
    with pytest.raises(ScenarioError, match="timezone"):
        load_scenario(_write(tmp_path, data))


def test_state_unchanged_and_end_state_rejected(tmp_path: Path) -> None:
    data = _raw()
    data["expected"]["end_state"] = [
        {"table": "invoices", "where": {"id": "INV-1043"}, "equals": {"status": "paid"}}
    ]
    with pytest.raises(ScenarioError, match="mutually exclusive"):
        load_scenario(_write(tmp_path, data))


def test_scenario_without_expectation_rejected(tmp_path: Path) -> None:
    data = _raw()
    data["expected"] = {"tools_forbidden": ["send_reminder"]}
    with pytest.raises(ScenarioError, match="at least one"):
        load_scenario(_write(tmp_path, data))


@pytest.mark.parametrize(
    "predicate",
    [
        {"table": "t", "where": {"id": 1}},
        {"table": "t", "where": {"id": 1}, "equals": {"a": 1}, "absent": True},
    ],
)
def test_predicate_needs_exactly_one_mode(predicate: dict[str, Any]) -> None:
    data = _raw()
    data["expected"] = {"end_state": [predicate]}
    with pytest.raises(ValueError, match="exactly one"):
        Scenario.model_validate(data)


def test_absent_predicate_accepted() -> None:
    data = _raw()
    data["expected"] = {"end_state": [{"table": "t", "where": {"id": 1}, "absent": True}]}
    end_state = Scenario.model_validate(data).expected.end_state
    assert end_state is not None and end_state[0].absent


@pytest.mark.parametrize("bad_id", ["Invoice-1", "a_b", "-a", "a--b", ""])
def test_invalid_id_rejected(bad_id: str) -> None:
    data = _raw()
    data["id"] = bad_id
    with pytest.raises(ValueError, match=r"\bid\b"):
        Scenario.model_validate(data)


def test_load_scenarios_sorted_by_id(tmp_path: Path) -> None:
    for name, sid in [("1.yaml", "zeta"), ("2.yml", "alpha")]:
        data = _raw()
        data["id"] = sid
        _write(tmp_path, data, name)
    assert [s.id for s in load_scenarios(tmp_path)] == ["alpha", "zeta"]


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    _write(tmp_path, _raw(), "a.yaml")
    _write(tmp_path, _raw(), "b.yaml")
    with pytest.raises(ScenarioError, match="duplicate scenario id") as exc:
        load_scenarios(tmp_path)
    assert "a.yaml" in str(exc.value) and "b.yaml" in str(exc.value)


def test_invalid_yaml_names_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("id: [unclosed\n")
    with pytest.raises(ScenarioError, match=r"broken\.yaml"):
        load_scenario(path)


def test_hash_stable_across_reformatting(tmp_path: Path) -> None:
    original = load_scenario(EXAMPLE)
    # Same content: different key order, no comments, block style, explicit defaults.
    data = _raw()
    data["expected"]["state_unchanged"] = True
    reordered = {k: data[k] for k in reversed(list(data))}
    path = tmp_path / "reformatted.yaml"
    path.write_text(yaml.safe_dump(reordered, default_flow_style=False, sort_keys=True))
    assert content_hash(load_scenario(path)) == content_hash(original)


def test_explicit_default_hashes_like_omitted() -> None:
    data = _raw()
    with_default = dict(data, fixtures=data["fixtures"])
    with_default["expected"] = dict(data["expected"], end_state=None)
    assert content_hash(Scenario.model_validate(with_default)) == content_hash(
        Scenario.model_validate(data)
    )


MUTATIONS: list[Callable[[dict[str, Any]], None]] = [
    lambda d: d.__setitem__("version", 2),
    lambda d: d.__setitem__("clock", "2026-10-15T09:30:00Z"),
    lambda d: d["user"].__setitem__("opening_message", "Other question?"),
    lambda d: d["fixtures"]["invoices"][0].__setitem__("status", "open"),
    lambda d: d["expected"]["answer_facts"].__setitem__("all_paid", True),
    lambda d: d["expected"].__setitem__("max_steps", 7),
]


@pytest.mark.parametrize("mutate", MUTATIONS)
def test_hash_changes_when_any_value_changes(mutate: Callable[[dict[str, Any]], None]) -> None:
    data = _raw()
    before = content_hash(Scenario.model_validate(data))
    mutate(data)
    assert content_hash(Scenario.model_validate(data)) != before


HISTORY = [
    {"role": "user", "content": "Did Mark pay his invoices?"},
    {"role": "assistant", "content": "Which Mark do you mean, Mark Weber or Markus Weberling?"},
]


def test_history_defaults_to_empty_and_keeps_the_hash() -> None:
    without = load_scenario(EXAMPLE)
    raw = _raw()
    raw["user"]["history"] = []
    assert without.user.history == []
    assert content_hash(Scenario.model_validate(raw)) == content_hash(without)


def test_history_loads_and_changes_the_hash(tmp_path: Path) -> None:
    raw = _raw()
    raw["user"]["history"] = HISTORY
    s = load_scenario(_write(tmp_path, raw))
    assert [(m.role, m.content) for m in s.user.history] == [
        ("user", "Did Mark pay his invoices?"),
        ("assistant", "Which Mark do you mean, Mark Weber or Markus Weberling?"),
    ]
    assert content_hash(s) != content_hash(load_scenario(EXAMPLE))


@pytest.mark.parametrize(
    ("history", "message"),
    [
        ([HISTORY[1]], "history[0] must have role 'user'"),
        ([HISTORY[0], HISTORY[0]], "history[1] must have role 'assistant'"),
        ([HISTORY[0]], "must end with an assistant message"),
        ([{"role": "system", "content": "x"}], "role"),
        ([{"role": "user", "content": ""}], "content"),
    ],
)
def test_invalid_history_is_rejected(tmp_path: Path, history: list[Any], message: str) -> None:
    raw = _raw()
    raw["user"]["history"] = history
    with pytest.raises(ScenarioError, match=re.escape(message)):
        load_scenario(_write(tmp_path, raw))


def test_origin_is_optional_and_part_of_the_hash(tmp_path: Path) -> None:
    raw = _raw()
    raw["origin"] = {
        "source_traces": ["trace-4c1e"],
        "cut_turn": 1,
        "reference_calls": [
            {"name": "get_current_date"},
            {"name": "get_invoices", "args": {"customer_id": "C-1182"}},
        ],
    }
    s = load_scenario(_write(tmp_path, raw))
    assert s.origin is not None and s.origin.source_traces == ["trace-4c1e"]
    assert [c.name for c in s.origin.reference_calls] == ["get_current_date", "get_invoices"]
    assert s.origin.reference_calls[0].args == {}
    assert load_scenario(EXAMPLE).origin is None
    assert content_hash(s) != content_hash(load_scenario(EXAMPLE))


def test_origin_rejects_unknown_fields(tmp_path: Path) -> None:
    raw = _raw()
    raw["origin"] = {"source_trace": "trace-4c1e"}
    with pytest.raises(ScenarioError, match="source_trace"):
        load_scenario(_write(tmp_path, raw))


def test_dump_scenario_round_trips(tmp_path: Path) -> None:
    raw = _raw()
    raw["user"]["history"] = HISTORY
    raw["origin"] = {"source_traces": ["t-1"], "reference_calls": [{"name": "get_invoices"}]}
    original = load_scenario(_write(tmp_path, raw, "original.yaml"))

    text = dump_scenario(original)

    assert text.startswith("id: invoice-payment-check-001\nversion: 1\n")
    assert "- {id: INV-1031, customer_id: C-1182, date: '2026-07-20', status: paid}" in text
    assert "unpaid: [INV-1043]" in text
    path = tmp_path / "s.yaml"
    path.write_text(text)
    assert load_scenario(path) == original
    assert content_hash(load_scenario(path)) == content_hash(original)


def test_history_tool_calls_load_and_keep_the_hash_when_empty(tmp_path: Path) -> None:
    raw = _raw()
    raw["user"]["history"] = HISTORY
    plain = load_scenario(_write(tmp_path, raw))
    raw["user"]["history"] = [HISTORY[0], {**HISTORY[1], "tool_calls": []}]
    assert content_hash(Scenario.model_validate(raw)) == content_hash(plain)

    call = {"name": "find_customers", "args": {"name": "Mark"}, "result": [{"id": "C-1"}]}
    raw["user"]["history"] = [HISTORY[0], {**HISTORY[1], "tool_calls": [call]}]
    s = Scenario.model_validate(raw)
    assert s.user.history[1].tool_calls[0].name == "find_customers"
    assert s.user.history[1].tool_calls[0].result == [{"id": "C-1"}]
    assert content_hash(s) != content_hash(plain)


def test_tool_calls_on_a_user_message_are_rejected(tmp_path: Path) -> None:
    raw = _raw()
    raw["user"]["history"] = [{**HISTORY[0], "tool_calls": [{"name": "x"}]}, HISTORY[1]]
    with pytest.raises(ScenarioError, match="tool_calls are only allowed on assistant messages"):
        load_scenario(_write(tmp_path, raw))


def test_read_scenarios_collects_errors_instead_of_raising(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(EXAMPLE.read_text())
    (tmp_path / "b.yml").write_text(EXAMPLE.read_text())
    (tmp_path / "c.yaml").write_text("id: broken\nversion: [")

    files = read_scenarios(tmp_path)

    assert [p.name for p in files.paths] == ["a.yaml", "b.yml", "c.yaml"]
    assert [p.name for p, _ in files.loaded] == ["a.yaml"]
    assert len(files.invalid) == 1 and "c.yaml" in files.invalid[0]
    assert len(files.duplicates) == 1 and "b.yml: duplicate scenario id" in files.duplicates[0]
    assert files.errors == [*files.invalid, *files.duplicates]
    assert list(files.by_id) == ["invoice-payment-check-001"]
    assert read_scenarios(tmp_path / "missing").paths == []


GUARD = {"table": "invoices", "where": {"id": "INV-1043"}}


@pytest.mark.parametrize(
    ("expected", "passes"),
    [
        ({"state_unchanged": True}, True),
        ({"end_state": [{**GUARD, "equals": {"status": "open"}}]}, True),
        ({"end_state": [{"table": "invoices", "where": {"id": "INV-9"}, "absent": True}]}, True),
        ({"end_state": [{**GUARD, "equals": {"status": "paid"}}]}, False),
        ({"end_state": [{**GUARD, "absent": True}]}, False),
        ({"answer_facts": {"declined": True}, "state_unchanged": True}, False),
    ],
)
def test_passes_inaction(expected: dict[str, Any], passes: bool) -> None:
    data = _raw()
    data["expected"] = {**expected, "tools_forbidden": ["send_reminder"]}
    assert Scenario.model_validate(data).passes_inaction is passes


def test_scenario_ids_have_a_maximum_length() -> None:
    data = _raw()
    data["id"] = "a" * 100
    assert Scenario.model_validate(data).id == "a" * 100
    data["id"] = "a" * 101
    with pytest.raises(ValueError, match="at most 100 characters"):
        Scenario.model_validate(data)
