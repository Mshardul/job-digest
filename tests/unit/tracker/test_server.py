from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.exc import SQLAlchemyError

from job_digest.config.profile import Profile
from job_digest.local_server import MAX_BODY_BYTES
from job_digest.storage.base import SentRow, Storage
from job_digest.tracker.server import PAGE_PATH, TrackerApp

NOW = datetime(2026, 1, 10, tzinfo=UTC)
HOST = "127.0.0.1:8766"


class FakeStore:
    def __init__(self) -> None:
        self.row = SentRow(
            user_id="me",
            profile_id="a",
            job_id=1,
            sent_at=NOW,
            title="Secret Title",
            company="Acme",
            apply_url="https://example.test/1",
            score=70,
            matched_tier=40,
            skills=[],
            verdict=None,
            status="new",
            note="",
            applied_at=None,
        )
        self.writes: list[tuple[Any, ...]] = []
        self.failure: Exception | None = None

    def sent_rows(self, user_id: str) -> list[SentRow]:
        if self.failure:
            raise self.failure
        return [self.row] if user_id == "me" else []

    def set_verdict(self, *args: Any) -> None:
        self.writes.append(("verdict", *args))
        self.row = self.row.model_copy(update={"verdict": args[3]})

    def set_tracking(self, *args: Any) -> None:
        self.writes.append(("tracking", *args))
        changes = {"status": args[2], "note": args[3]}
        self.row = self.row.model_copy(
            update={key: value for key, value in changes.items() if value is not None}
        )


PROFILE = Profile.model_validate(
    {
        "id": "a",
        "name": "Backend",
        "profile_version": 1,
        "user_id": "me",
        "timezone": "UTC",
        "eligible_regions": ["Worldwide"],
        "min_fit": 45,
        "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
    }
)


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def app(store: FakeStore) -> TrackerApp:
    return TrackerApp(cast(Storage, store), [PROFILE], "tok", 8766, lambda: NOW)


def call(
    app: TrackerApp,
    method: str,
    path: str,
    body: object = None,
    *,
    token: str = "tok",
) -> tuple[int, Any]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Host": HOST, "X-Tracker-Token": token}
    status, content_type, payload = app.handle(method, path, headers, raw)
    if content_type.startswith("application/json"):
        return status, json.loads(payload)
    return status, payload.decode()


VERDICT = {"user_id": "me", "profile_id": "a", "job_id": 1, "verdict": "good"}
TRACKING = {"user_id": "me", "job_id": 1, "status": "applied", "note": "ok"}


def test_refuses_a_bad_token(app: TrackerApp) -> None:
    assert call(app, "GET", "/api/rows", token="no")[0] == 403
    assert call(app, "GET", "/?token=no")[0] == 403


def test_serves_the_page_and_rows(app: TrackerApp) -> None:
    status, page = call(app, "GET", "/?token=tok")
    assert status == 200 and "<table" in page
    status, data = call(app, "GET", "/api/rows")
    assert status == 200
    assert data["rows"][0]["title"] == "Secret Title"
    assert data["statuses"][0] == "new" and len(data["statuses"]) == 9


def test_saves_a_verdict(app: TrackerApp, store: FakeStore) -> None:
    status, data = call(app, "POST", "/api/verdict", VERDICT)
    assert status == 200 and data["rows"][0]["verdict"] == "good"
    assert store.writes == [("verdict", "me", "a", 1, "good", NOW)]


def test_saves_tracking(app: TrackerApp, store: FakeStore) -> None:
    markup = {**TRACKING, "note": "<img src=x onerror=alert(1)>"}
    status, data = call(app, "POST", "/api/tracking", markup)
    assert status == 200
    assert data["rows"][0]["note"] == markup["note"]
    assert store.writes == [("tracking", "me", 1, "applied", markup["note"], NOW)]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/verdict", {**VERDICT, "verdict": "great"}),
        ("/api/verdict", {**VERDICT, "job_id": "1"}),
        ("/api/verdict", {**VERDICT, "job_id": True}),
        ("/api/verdict", {**VERDICT, "profile_id": None}),
        ("/api/tracking", {**TRACKING, "status": "ghosted"}),
        ("/api/tracking", {**TRACKING, "note": "x" * 501}),
        ("/api/tracking", {**TRACKING, "note": 5}),
        ("/api/tracking", {"user_id": "me", "job_id": 1}),
        ("/api/tracking", b"not json"),
        ("/api/tracking", []),
    ],
)
def test_bad_requests_store_nothing(
    app: TrackerApp, store: FakeStore, path: str, body: object
) -> None:
    assert call(app, "POST", path, body)[0] == 400
    assert store.writes == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/verdict", {**VERDICT, "job_id": 2}),
        ("/api/verdict", {**VERDICT, "profile_id": "b"}),
        ("/api/verdict", {**VERDICT, "user_id": "other"}),
        ("/api/tracking", {**TRACKING, "job_id": 2}),
        ("/api/nothing", {}),
    ],
)
def test_unsent_jobs_are_not_found(
    app: TrackerApp, store: FakeStore, path: str, body: object
) -> None:
    assert call(app, "POST", path, body)[0] == 404
    assert store.writes == []


@pytest.mark.parametrize(
    ("changed", "stored"),
    [
        ({"status": "applied"}, ("applied", None)),
        ({"note": ""}, (None, "")),
    ],
)
def test_saves_only_the_field_sent(
    app: TrackerApp, store: FakeStore, changed: dict[str, str], stored: tuple[Any, Any]
) -> None:
    body = {"user_id": "me", "job_id": 1, **changed}
    assert call(app, "POST", "/api/tracking", body)[0] == 200
    assert store.writes == [("tracking", "me", 1, *stored, NOW)]


def test_large_body_is_refused(app: TrackerApp) -> None:
    body = b"x" * (MAX_BODY_BYTES + 1)
    assert call(app, "POST", "/api/tracking", body)[0] == 413


@pytest.mark.parametrize(
    "failure", [SQLAlchemyError("host.example"), ValueError("host.example")]
)
def test_failures_show_only_the_type(
    app: TrackerApp, store: FakeStore, failure: Exception
) -> None:
    store.failure = failure
    status, data = call(app, "GET", "/api/rows")
    assert status == 500
    assert type(failure).__name__ in data["error"]
    assert "host.example" not in data["error"]


def test_saves_are_logged_without_content(
    app: TrackerApp, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        call(app, "POST", "/api/tracking", {**TRACKING, "note": "private note"})
    assert "private note" not in caplog.text
    assert "Secret Title" not in caplog.text


def test_page_never_builds_markup_from_data() -> None:
    assert "innerHTML" not in PAGE_PATH.read_text(encoding="utf-8")
