"""Fixtures for the ticketing tests: one server per module, reset before each test."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from ticketing_helpers import Helpdesk, start_helpdesk


@pytest.fixture(scope="module")
def running_helpdesk(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Helpdesk]:
    """Start one server per test module."""
    helpdesk, process = start_helpdesk(Path(tmp_path_factory.mktemp("helpdesk")))
    try:
        yield helpdesk
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def helpdesk(running_helpdesk: Helpdesk) -> Helpdesk:
    """The running server with the test data and no mail."""
    running_helpdesk.reset()
    return running_helpdesk
