from __future__ import annotations

from email.message import EmailMessage

import pytest

from job_digest.notifiers.smtp import SmtpNotifier
from job_digest.renderers.message import RenderedEmail


class FakeSMTP:
    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self.started_tls = False
        self.logged_in: tuple[str, str] | None = None
        self.sent: EmailMessage | None = None
        self.closed = False

    def starttls(self) -> None:
        self.started_tls = True

    def login(self, username: str, password: str) -> None:
        self.logged_in = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.sent = message

    def quit(self) -> None:
        self.closed = True

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *args: object) -> None:
        self.quit()


def test_sends_multipart_with_starttls_and_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeSMTP("smtp.example.test", 587)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    notifier = SmtpNotifier(smtp_factory=lambda host, port, timeout=30: fake)
    email = RenderedEmail(subject="Hello", text="plain", html="<p>html</p>")
    notifier.send("to@example.test", email)
    assert fake.started_tls
    assert fake.logged_in == ("sender@example.test", "secret")
    assert fake.sent is not None
    assert fake.sent["From"] == "sender@example.test"
    assert fake.sent["To"] == "to@example.test"
    assert fake.sent["Subject"] == "Hello"
    payload = fake.sent.get_body(preferencelist=("plain", "html"))
    assert payload is not None


def test_smtp_uses_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def factory(host: str, port: int, timeout: int = 0) -> FakeSMTP:
        seen["timeout"] = timeout
        return FakeSMTP(host, port)

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    notifier = SmtpNotifier(smtp_factory=factory)
    notifier.send(
        "to@example.test",
        RenderedEmail(subject="Hello", text="plain", html="<p>html</p>"),
    )
    assert seen["timeout"] == 30


def test_smtp_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    class BoomSMTP(FakeSMTP):
        def login(self, username: str, password: str) -> None:
            raise OSError("smtp down")

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    notifier = SmtpNotifier(
        smtp_factory=lambda host, port, timeout=30: BoomSMTP(host, port)
    )
    with pytest.raises(OSError, match="smtp down"):
        notifier.send(
            "to@example.test",
            RenderedEmail(subject="Hello", text="plain", html="<p>html</p>"),
        )
