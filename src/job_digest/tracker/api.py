"""The job tracker half of the local app."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, get_args

from job_digest.config.profile import Profile
from job_digest.local_server import Response, error_response, json_response
from job_digest.storage.base import SentRow, Storage, TrackStatus, Verdict
from job_digest.tracker.view import table_rows

logger = logging.getLogger(__name__)

MAX_NOTE_CHARS = 500
MAX_BULK_ITEMS = 1000
STATUSES: tuple[str, ...] = get_args(TrackStatus)
VERDICTS: tuple[str, ...] = get_args(Verdict)


def _is_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class TrackerApi:
    PATHS = frozenset({"/api/rows", "/api/verdict", "/api/tracking", "/api/bulk"})

    def __init__(
        self,
        store: Storage,
        profiles: Sequence[Profile],
        now: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._profiles = profiles
        self._users = sorted({profile.user_id for profile in profiles})
        self._now = now
        # One request at a time, so two saves cannot race each other.
        self._lock = threading.Lock()

    def api(self, method: str, path: str, body: bytes) -> Response:
        with self._lock:
            try:
                return self._api(method, path, body)
            except Exception as exc:
                # The message can hold the database host or stored text.
                name = type(exc).__name__
                logger.error("tracker request failed: %s", name)
                return error_response(500, f"Could not use the database ({name}).")

    def _api(self, method: str, path: str, body: bytes) -> Response:
        if method == "GET" and path == "/api/rows":
            return self._table()
        if method == "POST" and path in self.PATHS - {"/api/rows"}:
            try:
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return error_response(400, "bad request")
            if path == "/api/verdict":
                return self._verdict(data)
            if path == "/api/bulk":
                return self._bulk(data)
            return self._tracking(data)
        return error_response(404, "not found")

    def _sent(self) -> list[SentRow]:
        return [row for user in self._users for row in self._store.sent_rows(user)]

    def _sent_job(self, user: str, job: int) -> list[SentRow]:
        return self._store.sent_rows(user, job) if user in self._users else []

    def _table(self, sent: list[SentRow] | None = None) -> Response:
        # A save replies with its own job only; the page updates rows in place.
        rows = table_rows(
            self._sent() if sent is None else sent, self._profiles, self._now()
        )
        return json_response(200, {"rows": rows, "statuses": STATUSES})

    def _verdict(self, data: dict[str, Any]) -> Response:
        user, profile = data.get("user_id"), data.get("profile_id")
        job, verdict = data.get("job_id"), data.get("verdict")
        if not (
            isinstance(user, str)
            and isinstance(profile, str)
            and _is_id(job)
            and (verdict is None or verdict in VERDICTS)
        ):
            return error_response(400, "bad request")
        if profile not in {
            row.profile_id for row in self._sent_job(user, data["job_id"])
        }:
            return error_response(404, "That job was not sent.")
        self._store.set_verdict(user, profile, data["job_id"], verdict, self._now())
        logger.info("tracker: verdict saved")
        return self._table(self._sent_job(user, data["job_id"]))

    def _tracking(self, data: dict[str, Any]) -> Response:
        user, job = data.get("user_id"), data.get("job_id")
        status, note = data.get("status"), data.get("note")
        if not (
            isinstance(user, str)
            and _is_id(job)
            and (status is None or status in STATUSES)
            and (
                note is None or (isinstance(note, str) and len(note) <= MAX_NOTE_CHARS)
            )
            and (status is not None or note is not None)
        ):
            return error_response(400, "bad request")
        if not self._sent_job(user, data["job_id"]):
            return error_response(404, "That job was not sent.")
        self._store.set_tracking(user, data["job_id"], status, note, self._now())
        logger.info("tracker: status saved")
        return self._table(self._sent_job(user, data["job_id"]))

    def _bulk(self, data: dict[str, Any]) -> Response:
        items = data.get("items")
        status, verdict = data.get("status"), data.get("verdict")
        if not (
            isinstance(items, list)
            and 0 < len(items) <= MAX_BULK_ITEMS
            and all(
                isinstance(item, dict)
                and isinstance(item.get("user_id"), str)
                and isinstance(item.get("profile_id"), str)
                and _is_id(item.get("job_id"))
                for item in items
            )
            and (status is None) != (verdict is None)
            and (status is None or status in STATUSES)
            and (verdict is None or verdict in VERDICTS)
        ):
            return error_response(400, "bad request")
        picked = dict.fromkeys(
            (item["user_id"], item["profile_id"], item["job_id"]) for item in items
        )
        sent = {(row.user_id, row.profile_id, row.job_id) for row in self._sent()}
        # All or nothing is checked before the first write.
        if not picked.keys() <= sent:
            return error_response(404, "That job was not sent.")
        jobs = dict.fromkeys((user, job) for user, _, job in picked)
        if status is not None:
            self._store.set_statuses(list(jobs), status, self._now())
        else:
            self._store.set_verdicts(list(picked), verdict, self._now())
        logger.info("tracker: %d rows changed", len(picked))
        return self._table(
            [row for row in self._sent() if (row.user_id, row.job_id) in jobs]
        )
