"""The drafting pipeline on the invoicing trace test set (``traces/expected.yaml``)."""

import os
import shutil
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from dotenv import find_dotenv, load_dotenv

from probelauf import JsonCompleter, Scenario, Trace, load_scenario, load_traces, select_cut
from probelauf.config import load_project
from probelauf.drafting import draft_traces

EXAMPLE_DIR = Path(__file__).resolve().parents[1]
EXPECTED: dict[str, dict[str, Any]] = yaml.safe_load(
    (EXAMPLE_DIR / "traces" / "expected.yaml").read_text()
)


def _traces() -> list[Trace]:
    return load_traces(load_project(EXAMPLE_DIR).make_trace_source()).traces


def test_expectations_cover_exactly_the_traces_with_a_cut() -> None:
    cuts = {t.id: select_cut(t) for t in _traces()}
    assert set(EXPECTED) == {tid for tid, cut in cuts.items() if cut is not None}
    for tid, expectation in EXPECTED.items():
        cut = cuts[tid]
        assert cut is not None
        assert cut.turn in (None, expectation["cut_turn"]), tid


def mismatches(scenario: Scenario, expectation: dict[str, Any]) -> list[str]:
    """What a drafted scenario gets wrong compared to ``traces/expected.yaml``."""
    problems: list[str] = []
    origin = scenario.origin
    if origin is None or origin.cut_turn != expectation["cut_turn"]:
        problems.append(f"cut_turn {origin and origin.cut_turn} != {expectation['cut_turn']}")
    expected = scenario.expected
    if expectation["state"] == "unchanged":
        if not expected.state_unchanged:
            problems.append("expected state_unchanged")
    else:
        predicates = expected.end_state or []
        for want in expectation["state"]:
            if not any(_covers(p.model_dump(), want) for p in predicates):
                problems.append(f"missing end_state {want}")
    values = _fact_values(expected.answer_facts or {})
    problems += [f"fact {v} missing" for v in expectation.get("fact_values", []) if v not in values]
    problems += [
        f"fact {v} wrong" for v in expectation.get("fact_values_absent", []) if v in values
    ]
    missing = set(expectation.get("tools_forbidden", [])) - set(expected.tools_forbidden)
    problems += [f"{t} not forbidden" for t in sorted(missing)]
    return problems


def _covers(predicate: dict[str, Any], want: dict[str, Any]) -> bool:
    equals: dict[str, Any] = predicate["equals"] or {}
    wanted_equals: dict[str, Any] = want.get("equals", {})
    return bool(
        predicate["table"] == want["table"]
        and all(predicate["where"].get(k) == v for k, v in want["where"].items())
        and all(equals.get(k) == v for k, v in wanted_equals.items())
    )


def _fact_values(facts: dict[str, Any]) -> set[Any]:
    values: set[Any] = set()
    for value in facts.values():
        values.update(cast(list[Any], value) if isinstance(value, list) else [value])
    return values


@pytest.mark.e2e
def test_e2e_draft_the_test_set(tmp_path: Path) -> None:
    load_dotenv(find_dotenv(usecwd=True))
    if not os.environ.get("PROBELAUF_DRAFTER_MODEL"):
        pytest.skip("set PROBELAUF_DRAFTER_MODEL to run the drafting pipeline")
    shutil.copytree(
        EXAMPLE_DIR / ".probelauf", tmp_path / ".probelauf", ignore=shutil.ignore_patterns("runs")
    )
    project = load_project(tmp_path)
    model = JsonCompleter.from_env("PROBELAUF_DRAFTER", "drafting")

    summary = draft_traces(project, model)

    print(f"\ndrafter {model.model}")
    print("\n".join(summary.lines()))
    by_trace: dict[str, Scenario] = {}
    for path in project.draft.drafts_dir.glob("*.yaml"):
        scenario = load_scenario(path)
        assert scenario.origin is not None
        by_trace[scenario.origin.source_traces[0]] = scenario
    matched = 0
    for tid, expectation in EXPECTED.items():
        scenario = by_trace.get(tid)
        if scenario is None:
            print(f"{tid}  no draft: {summary.failed.get(tid)}")
            continue
        problems = mismatches(scenario, expectation)
        matched += not problems
        status = summary.validation[scenario.id]
        print(f"{tid}  {scenario.id:<40} validation {status:<7} " + ("; ".join(problems) or "ok"))
    n = len(EXPECTED)
    print(
        f"\nschema-valid and consistent {len(by_trace)}/{n}, "
        f"pass the policy config {sum(s == 'pass' for s in summary.validation.values())}/{n}, "
        f"expectation matches {matched}/{n}"
    )
    assert summary.skipped_no_consent == 0 and summary.skipped_no_feedback == 1
    assert by_trace, "no trace could be drafted"
