from __future__ import annotations

import json
import threading
import time
from typing import Any

from job_digest.local_server import Response, json_response
from job_digest.web.tracker_source import LazyTracker, TrackerUnavailable


class FakeTracker:
    def api(self, method: str, path: str, body: bytes) -> Response:
        return json_response(200, {"rows": []})


def rows(lazy: LazyTracker) -> tuple[int, Any]:
    status, _, payload = lazy.api("GET", "/api/rows", b"")
    return status, json.loads(payload).get("error")


def test_failure_shows_the_message_and_the_next_call_retries() -> None:
    calls: list[int] = []

    def opener() -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise TrackerUnavailable("DATABASE_URL is missing")
        return FakeTracker(), lambda: None

    lazy = LazyTracker(opener)
    assert rows(lazy) == (503, "DATABASE_URL is missing")
    assert rows(lazy) == (200, None)


def test_two_first_calls_open_once() -> None:
    calls: list[int] = []

    def opener() -> Any:
        calls.append(1)
        time.sleep(0.05)
        return FakeTracker(), lambda: None

    lazy = LazyTracker(opener)
    threads = [threading.Thread(target=rows, args=(lazy,)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1


def test_an_unexpected_failure_shows_only_its_type() -> None:
    def opener() -> Any:
        raise KeyError("secret-host")

    status, error = rows(LazyTracker(opener))
    assert status == 503
    assert "KeyError" in error
    assert "secret-host" not in error


def test_close_closes_only_what_was_opened() -> None:
    closed: list[int] = []
    lazy = LazyTracker(lambda: (FakeTracker(), lambda: closed.append(1)))
    lazy.close()
    assert closed == []
    rows(lazy)
    lazy.close()
    assert closed == [1]


def test_close_does_not_wait_for_a_slow_open() -> None:
    started, release = threading.Event(), threading.Event()

    def opener() -> Any:
        started.set()
        release.wait(5)
        return FakeTracker(), lambda: None

    lazy = LazyTracker(opener)
    opening = threading.Thread(target=rows, args=(lazy,))
    opening.start()
    try:
        assert started.wait(5)
        before = time.monotonic()
        lazy.close()
        assert time.monotonic() - before < 2
    finally:
        release.set()
        opening.join()
