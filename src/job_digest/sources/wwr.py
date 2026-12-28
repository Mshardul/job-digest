"""We Work Remotely job source adapter (RSS)."""

from __future__ import annotations

from calendar import timegm
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

import feedparser  # type: ignore[import-untyped]

from job_digest.models.job import Job
from job_digest.processing.normalize import (
    infer_seniority,
    normalize_company,
    normalize_title,
    title_regions,
)
from job_digest.sources.himalayas import SourceStats, _plain_text
from job_digest.sources.http import HttpClient, SourceError

FEEDS = {
    "backend": (
        "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"
    ),
    "devops": ("https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"),
    "programming": (
        "https://weworkremotely.com/categories/remote-programming-jobs.rss"
    ),
    "other": "https://weworkremotely.com/categories/all-other-remote-jobs.rss",
}
ACCEPT = "application/rss+xml, application/xml;q=0.9"
REGION_NAMES = {"USA": "United States", "UK": "United Kingdom"}


def _regions(value: str) -> list[str]:
    region = value.strip()
    # Empty means worldwide, the same as an empty Himalayas list.
    if not region or region == "Anywhere in the World":
        return []
    if region.endswith(" Only"):
        region = region.removesuffix(" Only")
        return [REGION_NAMES.get(region, region)]
    return [region]


def map_entry(entry: Any, now: datetime) -> Job | None:
    """Map one feed entry, or return None if it has no link or date."""
    link = str(entry.get("link") or "")
    published = entry.get("published_parsed")
    if not link or not published:
        return None
    heading = str(entry.get("title") or "")
    company, separator, title = heading.partition(": ")
    if not separator:
        company, title = "", heading
    employment = entry.get("type")
    skills = str(entry.get("skills") or "")
    return Job(
        source="wwr",
        source_job_id=str(entry.get("id") or link),
        source_url=link,
        apply_url=link,
        title=title,
        title_normalized=normalize_title(title),
        company=company,
        company_normalized=normalize_company(company),
        employment_type=str(employment) if employment else None,
        seniority=infer_seniority(title),
        # The feed says "Anywhere" for many jobs whose title names a place.
        regions=_regions(str(entry.get("region") or "")) or title_regions(title),
        posted_at=datetime.fromtimestamp(timegm(published), tz=UTC),
        first_seen_at=now,
        last_seen_at=now,
        description=_plain_text(str(entry.get("summary") or "")),
        tags=[item.strip() for item in skills.split(",") if item.strip()],
    )


class WwrSource:
    name = "wwr"
    complete_feed = False

    def __init__(self, client: HttpClient, now: Callable[[], datetime]) -> None:
        self._client = client
        self._now = now

    def fetch(self, queries: list[str], max_pages: int) -> Iterable[Job]:
        jobs, _stats = self.fetch_with_stats(queries, max_pages)
        return jobs

    def fetch_with_stats(
        self, queries: list[str], max_pages: int
    ) -> tuple[list[Job], SourceStats]:
        """Read one feed per query key. Feeds are not paginated."""
        jobs: dict[str, Job] = {}
        stats = SourceStats()
        for query in queries:
            try:
                for job in self._fetch_feed(query):
                    jobs.setdefault(job.source_job_id, job)
            except SourceError:
                stats.failed_queries += 1
        stats.requests = self._client.request_count
        stats.jobs = len(jobs)
        stats.http_statuses = dict(self._client.status_counts)
        return list(jobs.values()), stats

    def _fetch_feed(self, query: str) -> list[Job]:
        url = FEEDS.get(query)
        if url is None:
            raise SourceError("unknown feed")
        body = self._client.get_text(url, ACCEPT)
        # Bytes, so feedparser never treats the body as a URL to open.
        parsed = feedparser.parse(body.encode("utf-8"))
        if not parsed.get("version"):
            raise SourceError("response is not a feed")
        now = self._now()
        mapped = (map_entry(entry, now) for entry in parsed.entries)
        return [job for job in mapped if job is not None]
