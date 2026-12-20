"""Shared HTTP client with delay, User-Agent and backoff."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

RETRY_STATUSES = {429, 500, 502, 503, 504}
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)


class SourceError(Exception):
    """Raised when a source request fails after retries."""


class HttpClient:
    def __init__(
        self,
        user_agent: str,
        delay_seconds: float = 2.0,
        max_retries: int = 4,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = time.sleep,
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
        self.request_count = 0
        self.last_status: int | None = None
        self.status_counts: dict[str, int] = {}

    def get_json(self, url: str, params: dict[str, str | int]) -> Any:
        last_error: Exception | None = None
        host = urlparse(url).netloc or "source"
        for attempt in range(self._max_retries):
            if self._made_request and self._delay_seconds > 0:
                logger.info("waiting %.1fs before next request", self._delay_seconds)
                self._sleeper(self._delay_seconds)
            self._made_request = True
            self.request_count += 1
            logger.info(
                "http request %s attempt %s to %s",
                self.request_count,
                attempt + 1,
                host,
            )
            started = time.monotonic()
            try:
                response = self._client.get(url, params=params)
            except httpx.HTTPError as exc:
                last_error = exc
                self.last_status = None
                logger.info(
                    "http request %s failed after %.1fs",
                    self.request_count,
                    time.monotonic() - started,
                )
                if attempt < self._max_retries - 1:
                    self._sleeper(2**attempt)
                    continue
                raise SourceError(
                    f"request failed after {self._max_retries} attempts"
                ) from exc

            self.last_status = response.status_code
            key = str(response.status_code)
            self.status_counts[key] = self.status_counts.get(key, 0) + 1
            logger.info(
                "http request %s status %s in %.1fs",
                self.request_count,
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
            return response.json()

        raise SourceError(
            f"request failed after {self._max_retries} attempts"
        ) from last_error

    def close(self) -> None:
        self._client.close()
