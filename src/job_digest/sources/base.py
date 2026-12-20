"""Source protocol for Job Digest."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from job_digest.models.job import Job


class Source(Protocol):
    name: str
    complete_feed: bool = False

    def fetch(self, queries: list[str], max_pages: int) -> Iterable[Job]: ...
