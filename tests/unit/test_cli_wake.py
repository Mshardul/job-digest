from __future__ import annotations

from typing import Any

import pytest

from job_digest import cli


@pytest.fixture
def connected(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []

    class Engine:
        def dispose(self) -> None:
            pass

    def connect(url: str, **kwargs: Any) -> Engine:
        urls.append(url)
        return Engine()

    monkeypatch.setattr(cli, "create_engine_with_retry", connect)
    return urls


def test_a_remote_database_is_woken(
    connected: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db.example/x")
    cli.wake_database()
    assert connected == ["postgresql+psycopg://u:p@db.example/x"]


@pytest.mark.parametrize("url", ["", "sqlite:///job_digest.db"])
def test_nothing_to_wake(
    connected: list[str], monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    cli.wake_database()
    assert connected == []


def test_a_failed_wake_logs_only_the_type(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(url: str, **kwargs: Any) -> None:
        raise RuntimeError("db.example refused")

    monkeypatch.setattr(cli, "create_engine_with_retry", fail)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db.example/x")

    cli.wake_database()

    assert "RuntimeError" in caplog.text
    assert "db.example" not in caplog.text


def test_web_wakes_the_database_once_serving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    woken: list[bool] = []

    class Server:
        def __enter__(self) -> Server:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def serve_forever(self) -> None:
            raise KeyboardInterrupt

    class Thread:
        def __init__(self, target: Any, daemon: bool) -> None:
            assert daemon
            self.start = target

    monkeypatch.setattr(cli, "make_server", lambda app: Server())
    monkeypatch.setattr(cli.threading, "Thread", Thread)
    monkeypatch.setattr(cli, "wake_database", lambda: woken.append(True))

    assert cli.main(["web"], env={}) == 0
    assert woken == [True]
