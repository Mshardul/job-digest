from __future__ import annotations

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
