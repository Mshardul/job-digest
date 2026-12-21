"""Shared HTTP client with delay, User-Agent and backoff."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

RETRY_STATUSES = {429, 500, 502, 503, 504}
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

Delay = float | Callable[[], float]


class SourceError(Exception):
    """Raised when a source request fails after retries."""


class RequestCounter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.value = 0

    def next(self) -> int:
        with self._lock:
            self.value += 1
            return self.value


class HttpClient:
    def __init__(
        self,
        user_agent: str,
        delay_seconds: Delay = 2.0,
        max_retries: int = 4,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        request_counter: RequestCounter | None = None,
    ) -> None:
        self._user_agent = user_agent
        self._delay_seconds = delay_seconds
        self._max_retries = max_retries
        self._sleeper = sleeper
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            transport=transport,
            timeout=30.0,
        )
        self._made_request = False
        self._lock = threading.Lock()
        self._request_counter = request_counter
        self.request_count = 0
        self.last_status: int | None = None
        self.status_counts: dict[str, int] = {}

    def _next_delay(self) -> float:
        if callable(self._delay_seconds):
            return float(self._delay_seconds())
        return float(self._delay_seconds)

    def get_json(self, url: str, params: dict[str, str | int]) -> Any:
        return self._get(url, params=params).json()

    def get_text(self, url: str, accept: str) -> str:
        return self._get(url, headers={"Accept": accept}, follow_redirects=True).text

    def _get(
        self,
        url: str,
        params: dict[str, str | int] | None = None,
        headers: dict[str, str] | None = None,
        follow_redirects: bool = False,
    ) -> httpx.Response:
        last_error: Exception | None = None
        host = urlparse(url).netloc or "source"
        for attempt in range(self._max_retries):
            with self._lock:
                should_wait = self._made_request
                self._made_request = True
                self.request_count += 1
                request_no = (
                    self._request_counter.next()
                    if self._request_counter is not None
                    else self.request_count
                )
            if should_wait:
                delay = self._next_delay()
                if delay > 0:
                    logger.info("waiting %.1fs before next request", delay)
                    self._sleeper(delay)
            logger.info(
                "http request %s attempt %s to %s",
                request_no,
                attempt + 1,
                host,
            )
            started = time.monotonic()
            try:
                response = self._client.get(
                    url,
                    params=params,
                    headers=headers,
                    follow_redirects=follow_redirects,
                )
            except httpx.HTTPError as exc:
                last_error = exc
                with self._lock:
                    self.last_status = None
                logger.info(
                    "http request %s failed after %.1fs",
                    request_no,
                    time.monotonic() - started,
                )
                if attempt < self._max_retries - 1:
                    self._sleeper(2**attempt)
                    continue
                raise SourceError(
                    f"request failed after {self._max_retries} attempts"
                ) from exc

            key = str(response.status_code)
            with self._lock:
                self.last_status = response.status_code
                self.status_counts[key] = self.status_counts.get(key, 0) + 1
            logger.info(
                "http request %s status %s in %.1fs",
                request_no,
                response.status_code,
                time.monotonic() - started,
            )
            if response.status_code in RETRY_STATUSES:
                last_error = SourceError(f"HTTP {response.status_code}")
                if attempt < self._max_retries - 1:
                    self._sleeper(2**attempt)
                    continue
                raise SourceError(
                    f"HTTP {response.status_code} after {self._max_retries} attempts"
                )
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise SourceError(f"HTTP {response.status_code}") from exc
            return response

        raise SourceError(
            f"request failed after {self._max_retries} attempts"
        ) from last_error

    def close(self) -> None:
        self._client.close()
