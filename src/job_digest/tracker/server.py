"""The local server behind the tracker page."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from email.message import Message
from pathlib import Path
from typing import Any, get_args
from urllib.parse import urlsplit

from job_digest.config.profile import Profile
from job_digest.local_server import (
    HTML_TYPE,
    MAX_BODY_BYTES,
    Response,
    authorize,
    error_response,
    json_response,
)
from job_digest.storage.base import SentRow, Storage, TrackStatus, Verdict
from job_digest.tracker.view import table_rows

logger = logging.getLogger(__name__)

PAGE_PATH = Path(__file__).with_name("page.html")
MAX_NOTE_CHARS = 500
STATUSES: tuple[str, ...] = get_args(TrackStatus)
VERDICTS: tuple[str, ...] = get_args(Verdict)


def _is_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class TrackerApp:
    def __init__(
        self,
        store: Storage,
        profiles: Sequence[Profile],
        token: str,
        port: int,
        now: Callable[[], datetime],
    ) -> None:
        self.port = port
        self.token = token
        self._store = store
        self._profiles = profiles
        self._users = sorted({profile.user_id for profile in profiles})
        self._now = now
        # One request at a time, so two saves cannot race each other.
        self._lock = threading.Lock()

    def handle(
        self, method: str, path: str, headers: Mapping[str, str] | Message, body: bytes
    ) -> Response:
        refusal = authorize(
            method,
            path,
            headers,
            port=self.port,
            token=self.token,
            token_header="X-Tracker-Token",
        )
        if refusal:
            return refusal
        url = urlsplit(path)
        if method == "GET" and url.path == "/":
            return 200, HTML_TYPE, PAGE_PATH.read_bytes()
        if len(body) > MAX_BODY_BYTES:
            return error_response(413, "The request is too large.")
        with self._lock:
            try:
                return self._api(method, url.path, body)
            except Exception as exc:
                # The message can hold the database host or stored text.
                name = type(exc).__name__
                logger.error("tracker request failed: %s", name)
                return error_response(500, f"Could not use the database ({name}).")

    def _api(self, method: str, path: str, body: bytes) -> Response:
        if method == "GET" and path == "/api/rows":
            return self._table()
        if method == "POST" and path in ("/api/verdict", "/api/tracking"):
            try:
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return error_response(400, "bad request")
            if path == "/api/verdict":
                return self._verdict(data)
            return self._tracking(data)
        return error_response(404, "not found")

    def _sent(self) -> list[SentRow]:
        return [row for user in self._users for row in self._store.sent_rows(user)]

    def _table(self) -> Response:
        rows = table_rows(self._sent(), self._profiles, self._now())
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
        wanted = (user, profile, job)
        if wanted not in {(r.user_id, r.profile_id, r.job_id) for r in self._sent()}:
            return error_response(404, "That job was not sent.")
        self._store.set_verdict(user, profile, data["job_id"], verdict, self._now())
        logger.info("tracker: verdict saved")
        return self._table()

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
        if (user, job) not in {(r.user_id, r.job_id) for r in self._sent()}:
            return error_response(404, "That job was not sent.")
        self._store.set_tracking(user, data["job_id"], status, note, self._now())
        logger.info("tracker: status saved")
        return self._table()
