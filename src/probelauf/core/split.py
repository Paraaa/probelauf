"""Training and test set: which scenarios an optimizer may learn from, and which judge it.

A scenario's set is computed, not stored: it follows from a hash of its group, so released
benchmarks stay unchanged and a scenario keeps its set in every benchmark version. Scenarios
drafted from the same trace form one group and always land in the same set, so a variant of
a test scenario never ends up in training.
"""

import hashlib
from typing import Literal

from probelauf.core.scenario import Scenario

type Split = Literal["train", "test"]
"""The training set (``train``), or the test set (``test``)."""

SPLITS: tuple[Split, ...] = ("train", "test")
"""Both sets, training first."""


def split_group(scenario: Scenario) -> str:
    """Return the key that decides the scenario's set.

    Args:
        scenario (Scenario): The scenario.

    Returns:
        str: ``trace:<id>`` of its first source trace if it was drafted from one, else
        ``scenario:<id>``.
    """
    if scenario.origin is not None and scenario.origin.source_traces:
        return f"trace:{scenario.origin.source_traces[0]}"
    return f"scenario:{scenario.id}"


def split_of(scenario: Scenario, test_share: float) -> Split:
    """Return the set the scenario belongs to.

    The group key from :func:`split_group` is hashed to a number in ``[0, 1)``; below
    ``test_share`` means ``test``. The result depends only on the group and the share, and a
    larger share only moves scenarios from ``train`` to ``test``.

    Args:
        scenario (Scenario): The scenario.
        test_share (float): Expected share of the test set, from 0 to 1.

    Returns:
        Split: ``train`` or ``test``.
    """
    digest = hashlib.sha256(split_group(scenario).encode("utf-8")).digest()
    position = int.from_bytes(digest[:8], "big") / 2**64
    return "test" if position < test_share else "train"


def in_split(scenarios: list[Scenario], split: Split, test_share: float) -> list[Scenario]:
    """Return the scenarios of one set, in their order.

    Args:
        scenarios (list[Scenario]): All scenarios, e.g. of a benchmark.
        split (Split): The set to keep.
        test_share (float): Expected share of the test set, see :func:`split_of`.

    Returns:
        list[Scenario]: The scenarios whose :func:`split_of` is ``split``.
    """
    return [s for s in scenarios if split_of(s, test_share) == split]
