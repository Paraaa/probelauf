"""Several runs side by side: ``run_table`` and ``probelauf table``."""

from datetime import UTC, datetime

import pytest
from strategies import make_run

from probelauf import CompareError, OutcomeReport, Run, run_table


def _with(run: Run, **info: object) -> Run:
    return Run(info=run.info.model_copy(update=info), results=run.results, path=run.path)


def test_one_column_per_config_and_one_row_per_scenario() -> None:
    a = make_run({"s-1": ["pass", "pass"], "s-2": ["fail", "fail"]}, config="a")
    b = make_run({"s-1": ["pass", "fail"], "s-3": ["pass", "error"]}, config="b")

    table = run_table([a, b])

    assert [c.label for c in table.columns] == ["a", "b"]
    assert [(r.id, r.cells) for r in table.scenarios] == [
        (
            "s-1",
            [
                OutcomeReport(passed=2, failed=0, errors=0),
                OutcomeReport(passed=1, failed=1, errors=0),
            ],
        ),
        ("s-2", [OutcomeReport(passed=0, failed=2, errors=0), None]),
        ("s-3", [None, OutcomeReport(passed=1, failed=0, errors=1)]),
    ]
    assert table.columns[1].metrics.success_rate == 2 / 3


def test_runs_of_one_config_on_the_two_sets_share_a_column() -> None:
    train = _with(make_run({"s-1": ["pass"]}, config="a"), split="train", run_id="r-train")
    test = _with(make_run({"s-2": ["fail"]}, config="a"), split="test", run_id="r-test")

    table = run_table([train, test])

    assert len(table.columns) == 1 and table.columns[0].run_ids == ["r-train", "r-test"]
    assert [(r.id, r.split) for r in table.scenarios] == [("s-1", "train"), ("s-2", "test")]
    assert table.columns[0].metrics.success_rate == 0.5


def test_the_same_config_under_two_names_is_one_column_named_after_the_newest_run() -> None:
    first = make_run({"s-1": ["pass"]}, config="a")
    later = _with(
        make_run({"s-2": ["pass"]}, config="b"),
        config=first.info.config.model_copy(update={"name": "b"}),
        started_at=datetime(2026, 2, 1, tzinfo=UTC),
    )

    table = run_table([first, later])

    assert [(c.label, c.configs) for c in table.columns] == [("b", ["a", "b"])]


def test_one_name_with_two_hashes_shows_the_hash() -> None:
    a = make_run({"s-1": ["pass"]}, config="a")
    changed = _with(a, config=a.info.config.model_copy(update={"sha256": "ffff0000"}))

    table = run_table([a, changed])

    assert [c.label for c in table.columns] == [f"a@{a.info.config.sha256[:7]}", "a@ffff000"]


def test_different_environments_are_a_warning() -> None:
    table = run_table(
        [make_run({"s": ["pass"]}, "a", env="e1"), make_run({"s": ["pass"]}, "b", env="e2")]
    )

    assert table.warnings == ["the runs used different environment versions"]


def test_runs_on_different_benchmarks_are_refused() -> None:
    a = make_run({"s": ["pass"]}, "a")
    with pytest.raises(CompareError, match="different benchmarks: v1, v2"):
        run_table([a, _with(make_run({"s": ["pass"]}, "b"), benchmark="v2")])
    with pytest.raises(CompareError, match="no runs"):
        run_table([])
