"""Opens the job tracker, and so the database, on the first request for it."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Protocol

from job_digest.local_server import Response, error_response

logger = logging.getLogger(__name__)


class JsonApi(Protocol):
    def api(self, method: str, path: str, body: bytes) -> Response: ...


Opener = Callable[[], tuple[JsonApi, Callable[[], None]]]


class TrackerUnavailable(Exception):
    """The tracker cannot be opened; the message is safe to show on the page."""


class LazyTracker:
    def __init__(self, open_tracker: Opener) -> None:
        self._open = open_tracker
        self._opened: tuple[JsonApi, Callable[[], None]] | None = None
        self._lock = threading.Lock()

    def api(self, method: str, path: str, body: bytes) -> Response:
        try:
            with self._lock:
                # A failed open is not kept, so a later request tries again.
                if self._opened is None:
                    self._opened = self._open()
                tracker = self._opened[0]
        except TrackerUnavailable as exc:
            return error_response(503, str(exc))
        except Exception as exc:
            # The message can hold the database host or profile text.
            name = type(exc).__name__
            logger.error("tracker could not be opened: %s", name)
            return error_response(503, f"Could not open the job tracker ({name}).")
        return tracker.api(method, path, body)

    def close(self) -> None:
        # An open still in progress holds the lock, and waiting for it would
        # keep Ctrl-C from stopping the app. Process exit drops its connections.
        if not self._lock.acquire(timeout=0.5):
            return
        try:
            if self._opened:
                self._opened[1]()
                self._opened = None
        finally:
            self._lock.release()
