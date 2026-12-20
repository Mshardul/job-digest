"""SMTP notifier."""

from __future__ import annotations

import os
import smtplib
from collections.abc import Callable
from email.message import EmailMessage

from job_digest.renderers.message import RenderedEmail


class SmtpNotifier:
    def __init__(
        self,
        smtp_factory: Callable[..., smtplib.SMTP] | None = None,
    ) -> None:
        self._smtp_factory = smtp_factory or smtplib.SMTP

    def send(self, to: str, email: RenderedEmail) -> None:
        host = os.environ["SMTP_HOST"]
        port = int(os.environ["SMTP_PORT"])
        username = os.environ["SMTP_USERNAME"]
        password = os.environ["SMTP_PASSWORD"]
        message = EmailMessage()
        message["From"] = username
        message["To"] = to
        message["Subject"] = email.subject
        message.set_content(email.text)
        message.add_alternative(email.html, subtype="html")
        with self._smtp_factory(host, port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(username, password)
            smtp.send_message(message)
