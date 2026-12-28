from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from job_digest.local_server import MAX_BODY_BYTES, Response, json_response
from job_digest.web.app import WebApp
from job_digest.web.tracker_source import LazyTracker
from job_digest.wingman.web.api import WingmanApi
from job_digest.wingman.web.inputs import read_input

ANSWERS = """\
entries:
  - id: notice-period
    question: What is your notice period?
    kind: fact
    answer: 30 days.
"""
HOST = "127.0.0.1:8765"


class FakeTracker:
    def api(self, method: str, path: str, body: bytes) -> Response:
        return json_response(200, {"rows": []})


def make_web(tmp_path: Path, opener: Any) -> WebApp:
    answers = tmp_path / "answers.yaml"
    answers.write_text(ANSWERS, encoding="utf-8")
    return WebApp(WingmanApi(answers, read_input), LazyTracker(opener), "tok", 8765)


@pytest.fixture
def opened() -> list[str]:
    return []


@pytest.fixture
def web(tmp_path: Path, opened: list[str]) -> WebApp:
    def opener() -> Any:
        opened.append("open")
        return FakeTracker(), lambda: None

    return make_web(tmp_path, opener)


def call(
    web: WebApp,
    method: str,
    path: str,
    body: object = None,
    *,
    host: str = HOST,
    token: str = "tok",
) -> tuple[int, str]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Host": host, "X-Job-Digest-Token": token}
    status, _, payload = web.handle(method, path, headers, raw)
    return status, payload.decode()


def test_wrong_token_refused(web: WebApp, opened: list[str]) -> None:
    for path in ("/api/pairs", "/api/rows"):
        assert call(web, "GET", path, token="nope")[0] == 403
        assert call(web, "GET", path, token="")[0] == 403
    assert call(web, "GET", "/?token=nope")[0] == 403
    assert opened == []


def test_page_needs_the_token_in_the_url(web: WebApp) -> None:
    status, page = call(web, "GET", "/?token=tok", token="")
    assert status == 200
    assert "Job Digest" in page


def test_foreign_host_refused(web: WebApp) -> None:
    assert call(web, "GET", "/api/pairs", host="evil.example")[0] == 403


def test_localhost_names_accepted(web: WebApp) -> None:
    for host in ("127.0.0.1:8765", "localhost:8765"):
        assert call(web, "GET", "/api/pairs", host=host)[0] == 200


def test_large_body_is_refused(web: WebApp, opened: list[str]) -> None:
    body = b"x" * (MAX_BODY_BYTES + 1)
    assert call(web, "POST", "/api/tracking", body)[0] == 413
    assert call(web, "POST", "/api/review", body)[0] == 413
    assert opened == []


def test_page_and_wingman_paths_leave_the_database_closed(
    web: WebApp, opened: list[str]
) -> None:
    assert call(web, "GET", "/?token=tok")[0] == 200
    assert call(web, "GET", "/api/pairs")[0] == 200
    review = {"input": "x", "profile": None}
    assert call(web, "POST", "/api/review", review)[0] == 200
    assert opened == []


def test_jobs_path_opens_the_database(web: WebApp, opened: list[str]) -> None:
    assert call(web, "GET", "/api/rows")[0] == 200
    assert opened == ["open"]


def test_unknown_path(web: WebApp) -> None:
    assert call(web, "GET", "/api/nothing")[0] == 404


def test_answering_works_while_the_database_opens(tmp_path: Path) -> None:
    started, release = threading.Event(), threading.Event()

    def opener() -> Any:
        started.set()
        assert release.wait(5)
        return FakeTracker(), lambda: None

    web = make_web(tmp_path, opener)
    jobs = threading.Thread(target=call, args=(web, "GET", "/api/rows"))
    jobs.start()
    try:
        assert started.wait(5)
        assert call(web, "GET", "/api/pairs")[0] == 200
    finally:
        release.set()
        jobs.join()
