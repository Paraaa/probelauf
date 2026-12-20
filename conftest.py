"""Shared by every test folder: offline tests never start the real Claude Code."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_claude(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the ``claude-code`` backend at a missing executable, except in e2e tests.

    Probelauf's models default to Claude Code, so a test that forgets a fake would otherwise
    call the real ``claude`` and spend the developer's plan.
    """
    if request.node.get_closest_marker("e2e") is None:
        monkeypatch.setattr("probelauf.llm.CLAUDE_CODE_COMMAND", "/nonexistent/claude")
