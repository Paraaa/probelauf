"""Email to customers, through SMTP in production or into a folder during development.

The backend is chosen by ``TICKETING_MAIL_BACKEND``:

- ``smtp`` (default): send through ``TICKETING_SMTP_HOST`` (default ``localhost``) and
  ``TICKETING_SMTP_PORT`` (default 25).
- ``file``: write each message as one JSON file into ``TICKETING_MAIL_DIR``, for local
  development without a mail server.
"""

import json
import os
import smtplib
import uuid
from email.message import EmailMessage
from pathlib import Path

SENDER = "support@helpdesk.example"
"""From address of every message."""


class MailError(RuntimeError):
    """A message couldn't be sent."""


def send(to: str, subject: str, body: str) -> None:
    """Send one plain-text email with the configured backend.

    Args:
        to (str): Recipient address.
        subject (str): Subject line.
        body (str): Message text.

    Raises:
        MailError: The backend is unknown or failed.
    """
    backend = os.environ.get("TICKETING_MAIL_BACKEND", "smtp")
    if backend == "file":
        _write_file(to, subject, body)
    elif backend == "smtp":
        _send_smtp(to, subject, body)
    else:
        raise MailError(f"unknown TICKETING_MAIL_BACKEND {backend!r}, expected smtp or file")


def _write_file(to: str, subject: str, body: str) -> None:
    directory = os.environ.get("TICKETING_MAIL_DIR")
    if not directory:
        raise MailError("TICKETING_MAIL_BACKEND=file needs TICKETING_MAIL_DIR")
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    message = {"from": SENDER, "to": to, "subject": subject, "body": body}
    (path / f"{uuid.uuid4().hex}.json").write_text(json.dumps(message), encoding="utf-8")


def _send_smtp(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = SENDER
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    host = os.environ.get("TICKETING_SMTP_HOST", "localhost")
    port = int(os.environ.get("TICKETING_SMTP_PORT", "25"))
    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.send_message(message)
    except OSError as e:
        raise MailError(f"SMTP {host}:{port}: {e}") from e
