from __future__ import annotations

import logging

import httpx
import pytest

from job_digest.sources.http import HttpClient, SourceError


def test_user_agent_header_sent() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["user_agent"] = request.headers["User-Agent"]
        return httpx.Response(200, json={"ok": True})

    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    assert client.get_json("https://example.test/jobs", {"page": 1}) == {"ok": True}
    assert seen["user_agent"] == "JobDigest/0.1"


def test_backoff_on_429_then_success() -> None:
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, json={"error": "slow down"})
        return httpx.Response(200, json={"jobs": []})

    sleeps: list[float] = []
    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
        sleeper=sleeps.append,
    )
    assert client.get_json("https://example.test/jobs", {"page": 1}) == {"jobs": []}
    assert attempts["n"] == 2
    assert sleeps


def test_gives_up_after_max_retries_raises_source_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=0,
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    with pytest.raises(SourceError):
        client.get_json("https://example.test/jobs", {"page": 1})


def test_request_progress_logs_status_without_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    stream_handler = logging.Handler()
    records: list[str] = []

    def emit(record: logging.LogRecord) -> None:
        records.append(record.getMessage())

    stream_handler.emit = emit  # type: ignore[method-assign]
    log = logging.getLogger("job_digest.sources.http")
    log.disabled = False
    log.addHandler(stream_handler)
    log.setLevel(logging.INFO)
    try:
        client.get_json(
            "https://example.test/jobs",
            {"q": "secret-query-value", "page": 1},
        )
    finally:
        log.removeHandler(stream_handler)
    text = "\n".join(records)
    assert "http request 1" in text
    assert "status 200" in text
    assert "secret-query-value" not in text


def test_delay_callable_is_used_between_requests() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    sleeps: list[float] = []
    delays = iter([1.2, 1.8])
    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=lambda: next(delays),
        transport=httpx.MockTransport(handler),
        sleeper=sleeps.append,
    )
    client.get_json("https://example.test/jobs", {"page": 1})
    client.get_json("https://example.test/jobs", {"page": 2})
    assert sleeps == [1.2]


def test_get_text_sends_accept_retries_and_follows_redirect() -> None:
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429)
        if request.url.path == "/old":
            return httpx.Response(301, headers={"Location": "/new"})
        assert request.headers["Accept"] == "application/rss+xml"
        return httpx.Response(200, text="<rss/>")

    client = HttpClient(
        user_agent="test",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _: None,
    )
    body = client.get_text("https://example.test/old", "application/rss+xml")
    assert body == "<rss/>"
