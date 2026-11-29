"""Probelauf trace source for the invoicing example.

The invoicing system logs conversations as "chat logs", one JSON file each, in its own
format. :class:`ChatLogSource` converts them to :class:`probelauf.Trace`. A real system
would read from its logging backend here instead.

Chat log format::

    {
      "conversation": "c-001",               trace id
      "started": "2026-10-14T09:30:00Z",     start time
      "training_ok": true,                   consent
      "thumbs": "up" | "down" | null,        feedback on the whole conversation
      "note": "...",                         free text, kept as metadata
      "log": [
        {"who": "staff", "text": "..."},
        {"who": "bot", "text": "...", "thumbs": "down",
         "tools": [{"tool": "get_invoices", "input": {...}, "output": ...},
                   {"tool": "get_invoices", "input": {...}, "failed": "error message"}]}
      ]
    }
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from invoicing_example.paths import example_dir
from probelauf import Trace, TraceError, parse_trace

CHATLOG_DIR = example_dir() / "traces" / "chatlogs"
"""``traces/chatlogs/`` of the example, its recorded conversations."""

_THUMBS = {"up": "positive", "down": "negative"}
_ROLES = {"staff": "user", "bot": "assistant"}


class ChatLogSource:
    """:class:`~probelauf.TraceSource` that reads chat log JSON files from a directory.

    Attributes:
        directory (Path): Folder with one ``*.json`` chat log per conversation.
    """

    def __init__(self, directory: Path = CHATLOG_DIR) -> None:
        """Create the source.

        Args:
            directory (Path): Folder with the chat logs.
        """
        self.directory = directory

    def traces(self) -> Iterator[Trace]:
        """Yield every chat log with ``training_ok`` as a trace, sorted by file name.

        Chat logs without consent are skipped before they're converted. A database-backed
        source would leave them out in its query instead.

        Yields:
            Trace: One per chat log with consent.

        Raises:
            TraceError: A file can't be read or isn't a valid chat log.
        """
        for path in sorted(self.directory.glob("*.json")):
            try:
                data: object = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise TraceError(f"{path}: {e}") from e
            if not isinstance(data, dict):
                raise TraceError(f"{path}: not a chat log (expected a JSON object)")
            chatlog = cast(dict[str, Any], data)
            if chatlog.get("training_ok") is False:
                continue
            try:
                converted = to_trace_data(chatlog)
            except (KeyError, TypeError) as e:
                raise TraceError(f"{path}: not a chat log ({type(e).__name__}: {e})") from e
            yield parse_trace(converted, str(path))


def to_trace_data(chatlog: dict[str, Any]) -> dict[str, Any]:
    """Convert one parsed chat log to the data of a :class:`~probelauf.Trace`.

    Args:
        chatlog (dict[str, Any]): The parsed JSON, see the module docstring.

    Returns:
        dict[str, Any]: Input for :func:`probelauf.parse_trace`.

    Raises:
        KeyError: A required chat log field is missing.
    """
    return {
        "id": chatlog["conversation"],
        "timestamp": chatlog["started"],
        "consent": chatlog["training_ok"],
        "feedback": _feedback(chatlog.get("thumbs")),
        "metadata": {"note": chatlog["note"]} if chatlog.get("note") else {},
        "turns": [_turn(message) for message in chatlog["log"]],
    }


def _turn(message: dict[str, Any]) -> dict[str, Any]:
    turn: dict[str, Any] = {"role": _ROLES[message["who"]], "content": message["text"]}
    if message["who"] == "bot":
        turn["tool_calls"] = [
            {
                "name": t["tool"],
                "args": t.get("input", {}),
                "result": t.get("output"),
                "error": t.get("failed"),
            }
            for t in message.get("tools", [])
        ]
        turn["feedback"] = _feedback(message.get("thumbs"))
    return turn


def _feedback(thumbs: str | None) -> dict[str, str] | None:
    return {"rating": _THUMBS[thumbs]} if thumbs else None


def make_trace_source() -> ChatLogSource:
    """Return a :class:`ChatLogSource` for :data:`CHATLOG_DIR`, referenced from probelauf.toml."""
    return ChatLogSource()
