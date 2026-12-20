import json
import shutil
import sys
from pathlib import Path
from typing import Any, cast

import pytest

from probelauf import (
    ChatMessage,
    ClaudeCodeCompleter,
    Extractor,
    LlmError,
)

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
MESSAGES = [
    ChatMessage(role="system", content="Answer in JSON."),
    ChatMessage(role="user", content="Give me two."),
]

OK = {"type": "result", "subtype": "success", "is_error": False, "result": "{}"}


def _fake_claude(tmp_path: Path, reply: str, *, exit_code: int = 0, sleep: float = 0) -> Path:
    """Write an executable that records its call to ``call.json`` and prints ``reply``."""
    script = tmp_path / "claude"
    log = tmp_path / "call.json"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"time.sleep({sleep})\n"
        "call = {'args': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.getcwd(),\n"
        "        'files': os.listdir('.')}\n"
        f"open({str(log)!r}, 'w').write(json.dumps(call))\n"
        f"sys.stdout.write({reply!r})\n"
        f"sys.exit({exit_code})\n"
    )
    script.chmod(0o755)
    return script


def _call(tmp_path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((tmp_path / "call.json").read_text()))


def _flag(args: list[str], name: str) -> str:
    return args[args.index(name) + 1]


def test_returns_the_structured_output(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK | {"structured_output": {"n": 2}}))
    completer = ClaudeCodeCompleter("haiku", command=str(claude))
    assert json.loads(completer.complete(MESSAGES, SCHEMA)) == {"n": 2}
    assert completer.model == "claude-code/haiku"


def test_sees_only_the_prompt(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK | {"structured_output": {"n": 2}}))
    ClaudeCodeCompleter("haiku", command=str(claude)).complete(MESSAGES, SCHEMA)
    call = _call(tmp_path)
    args = call["args"]
    assert "--print" in args
    assert _flag(args, "--tools") == ""
    assert "--strict-mcp-config" in args
    assert "--disable-slash-commands" in args
    assert _flag(args, "--model") == "haiku"
    assert json.loads(_flag(args, "--json-schema")) == SCHEMA
    assert _flag(args, "--system-prompt") == "Answer in JSON."
    assert call["stdin"] == "Give me two."
    assert call["files"] == []
    assert Path(call["cwd"]).resolve() != Path.cwd().resolve()
    assert not Path(call["cwd"]).exists()


def test_a_conversation_is_sent_as_a_transcript(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK | {"structured_output": {"n": 2}}))
    messages = [
        *MESSAGES,
        ChatMessage(role="assistant", content="nope"),
        ChatMessage(role="user", content="That reply is invalid."),
    ]
    ClaudeCodeCompleter("haiku", command=str(claude)).complete(messages, SCHEMA)
    stdin = _call(tmp_path)["stdin"]
    assert stdin == "[user]\nGive me two.\n\n[assistant]\nnope\n\n[user]\nThat reply is invalid."


def test_without_structured_output_the_result_text_is_returned(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK | {"result": '{"n": 3}'}))
    reply = ClaudeCodeCompleter("haiku", command=str(claude)).complete(MESSAGES, SCHEMA)
    assert json.loads(reply) == {"n": 3}


def test_missing_claude() -> None:
    completer = ClaudeCodeCompleter("haiku", command="/nonexistent/claude")
    with pytest.raises(LlmError, match="not found: install Claude Code"):
        completer.complete(MESSAGES, SCHEMA)


def test_reported_error_is_an_llm_error(tmp_path: Path) -> None:
    reply = OK | {"subtype": "success", "is_error": True, "result": "Not logged in"}
    claude = _fake_claude(tmp_path, json.dumps(reply), exit_code=1)
    with pytest.raises(LlmError, match="claude-code/haiku failed: Not logged in"):
        ClaudeCodeCompleter("haiku", command=str(claude)).complete(MESSAGES, SCHEMA)


def test_output_that_is_no_json_is_an_llm_error(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, "usage limit reached", exit_code=1)
    with pytest.raises(LlmError, match="usage limit reached"):
        ClaudeCodeCompleter("haiku", command=str(claude)).complete(MESSAGES, SCHEMA)


def test_timeout_is_an_llm_error(tmp_path: Path) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK), sleep=5)
    completer = ClaudeCodeCompleter("haiku", command=str(claude), timeout=0.5)
    with pytest.raises(LlmError, match=r"took longer than 0\.5 s"):
        completer.complete(MESSAGES, SCHEMA)


@pytest.mark.e2e
@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code isn't installed")
def test_real_claude_code_answers_with_the_schema() -> None:
    reply = ClaudeCodeCompleter("haiku").complete(MESSAGES, SCHEMA)
    assert isinstance(json.loads(reply)["n"], int)


def test_extractor_reads_facts_through_claude_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = _fake_claude(tmp_path, json.dumps(OK | {"structured_output": {"total": 899.0}}))
    extractor = Extractor("haiku", backend="claude-code")
    monkeypatch.setattr(extractor, "_completer", ClaudeCodeCompleter("haiku", command=str(claude)))
    facts = extractor.extract("How much is open?", "899 EUR are open.", {"total": 899.0})
    assert facts == {"total": 899.0}
    call = _call(tmp_path)
    assert "899 EUR are open." in call["stdin"]
    assert "899.0" not in call["stdin"]


def test_openai_extractor_needs_a_client() -> None:
    with pytest.raises(ValueError, match="needs a client"):
        Extractor("local")
