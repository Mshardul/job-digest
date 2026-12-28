from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.exc import SQLAlchemyError

from job_digest.config.profile import Profile
from job_digest.storage.base import SentRow, Storage
from job_digest.tracker.api import TrackerApi

NOW = datetime(2026, 1, 10, tzinfo=UTC)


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
        self.reads: list[int | None] = []
        self.failure: Exception | None = None

    def sent_rows(self, user_id: str, job_id: int | None = None) -> list[SentRow]:
        if self.failure:
            raise self.failure
        self.reads.append(job_id)
        rows = [self.row, self.row.model_copy(update={"job_id": 9})]
        return [row for row in rows if user_id == "me" and job_id in (None, row.job_id)]

    def set_verdict(self, *args: Any) -> None:
        self.writes.append(("verdict", *args))
        self.row = self.row.model_copy(update={"verdict": args[3]})

    def set_tracking(self, *args: Any) -> None:
        self.writes.append(("tracking", *args))
        changes = {"status": args[2], "note": args[3]}
        self.row = self.row.model_copy(
            update={key: value for key, value in changes.items() if value is not None}
        )

    def set_verdicts(self, keys: Any, verdict: str | None, at: datetime) -> None:
        for user, profile, job in keys:
            self.set_verdict(user, profile, job, verdict, at)

    def set_statuses(self, jobs: Any, status: str, at: datetime) -> None:
        for user, job in jobs:
            self.set_tracking(user, job, status, None, at)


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
def app(store: FakeStore) -> TrackerApi:
    return TrackerApi(cast(Storage, store), [PROFILE], lambda: NOW)


def call(
    app: TrackerApi, method: str, path: str, body: object = None
) -> tuple[int, Any]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    status, _, payload = app.api(method, path, raw)
    return status, json.loads(payload)


VERDICT = {"user_id": "me", "profile_id": "a", "job_id": 1, "verdict": "good"}
TRACKING = {"user_id": "me", "job_id": 1, "status": "applied", "note": "ok"}


def test_serves_the_rows(app: TrackerApi) -> None:
    status, data = call(app, "GET", "/api/rows")
    assert status == 200
    assert data["rows"][0]["title"] == "Secret Title"
    assert data["statuses"][0] == "new" and len(data["statuses"]) == 9


def test_saves_a_verdict(app: TrackerApi, store: FakeStore) -> None:
    status, data = call(app, "POST", "/api/verdict", VERDICT)
    assert status == 200 and data["rows"][0]["verdict"] == "good"
    assert store.writes == [("verdict", "me", "a", 1, "good", NOW)]


def test_saves_tracking(app: TrackerApi, store: FakeStore) -> None:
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
    app: TrackerApi, store: FakeStore, path: str, body: object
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
    app: TrackerApi, store: FakeStore, path: str, body: object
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
    app: TrackerApi, store: FakeStore, changed: dict[str, str], stored: tuple[Any, Any]
) -> None:
    body = {"user_id": "me", "job_id": 1, **changed}
    assert call(app, "POST", "/api/tracking", body)[0] == 200
    assert store.writes == [("tracking", "me", 1, *stored, NOW)]


@pytest.mark.parametrize(
    "failure", [SQLAlchemyError("host.example"), ValueError("host.example")]
)
def test_failures_show_only_the_type(
    app: TrackerApi, store: FakeStore, failure: Exception
) -> None:
    store.failure = failure
    status, data = call(app, "GET", "/api/rows")
    assert status == 500
    assert type(failure).__name__ in data["error"]
    assert "host.example" not in data["error"]


def test_saves_are_logged_without_content(
    app: TrackerApi, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        call(app, "POST", "/api/tracking", {**TRACKING, "note": "private note"})
    assert "private note" not in caplog.text
    assert "Secret Title" not in caplog.text


@pytest.mark.parametrize(
    ("path", "body"), [("/api/verdict", VERDICT), ("/api/tracking", TRACKING)]
)
def test_a_save_reads_and_returns_only_that_job(
    app: TrackerApi, store: FakeStore, path: str, body: object
) -> None:
    status, data = call(app, "POST", path, body)

    assert status == 200
    assert [row["job_id"] for row in data["rows"]] == [1]
    assert store.reads == [1, 1]


def item(job_id: int = 1, profile_id: str = "a") -> dict[str, object]:
    return {"user_id": "me", "profile_id": profile_id, "job_id": job_id}


def test_bulk_status_is_written_once_per_job(app: TrackerApi, store: FakeStore) -> None:
    body = {"items": [item(1), item(1), item(9)], "status": "skipped"}
    status, data = call(app, "POST", "/api/bulk", body)
    assert status == 200
    assert [write[:4] for write in store.writes] == [
        ("tracking", "me", 1, "skipped"),
        ("tracking", "me", 9, "skipped"),
    ]
    assert {row["job_id"] for row in data["rows"]} == {1, 9}


def test_bulk_verdict_is_written_for_each_item(
    app: TrackerApi, store: FakeStore
) -> None:
    body = {"items": [item(1), item(9)], "verdict": "bad"}
    assert call(app, "POST", "/api/bulk", body)[0] == 200
    assert [write[:5] for write in store.writes] == [
        ("verdict", "me", "a", 1, "bad"),
        ("verdict", "me", "a", 9, "bad"),
    ]


@pytest.mark.parametrize(
    "unsent", [item(5), item(1, "other"), item(1) | {"user_id": "x"}]
)
def test_one_unsent_item_stops_the_whole_change(
    app: TrackerApi, store: FakeStore, unsent: dict[str, object]
) -> None:
    body = {"items": [item(1), unsent], "status": "saved"}
    assert call(app, "POST", "/api/bulk", body)[0] == 404
    assert store.writes == []


@pytest.mark.parametrize(
    "body",
    [
        {"items": [], "status": "saved"},
        {"items": "1", "status": "saved"},
        {"items": [{"user_id": "me", "job_id": 1}], "status": "saved"},
        {"items": [item()] * 1001, "status": "saved"},
        {"items": [item()]},
        {"items": [item()], "status": "saved", "verdict": "good"},
        {"items": [item()], "status": "nope"},
        {"items": [item()], "verdict": "nope"},
    ],
)
def test_bulk_rejects_a_bad_body(
    app: TrackerApi, store: FakeStore, body: object
) -> None:
    assert call(app, "POST", "/api/bulk", body)[0] == 400
    assert store.writes == []
