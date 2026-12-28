"""Jobicy job source adapter (JSON API)."""

from __future__ import annotations

import html
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl

from job_digest.models.job import Job
from job_digest.processing.normalize import (
    infer_seniority,
    location_regions,
    normalize_company,
    normalize_title,
)
from job_digest.sources.himalayas import SourceStats, _as_int, _plain_text
from job_digest.sources.http import HttpClient, SourceError

URL = "https://jobicy.com/api/jobs"
PAGE_SIZE = 100
PAY_PERIODS = {"hourly": "hour", "monthly": "month", "yearly": "year", "annual": "year"}


def map_listing(raw: Any, now: datetime) -> Job | None:
    """Map one listing, or return None if it has no id, URL or date."""
    if not isinstance(raw, dict):
        return None
    job_id, url = raw.get("id"), str(raw.get("url") or "")
    try:
        posted_at = datetime.fromisoformat(str(raw.get("pubDate")))
    except ValueError:
        return None
    if not job_id or not url:
        return None
    title = html.unescape(str(raw.get("jobTitle") or ""))
    company = html.unescape(str(raw.get("companyName") or ""))
    pay_min = _as_int(raw.get("salaryMin"))
    pay_max = _as_int(raw.get("salaryMax"))
    currency = period = pay_raw = None
    if pay_min or pay_max:
        currency = str(raw.get("salaryCurrency") or "") or None
        period = PAY_PERIODS.get(str(raw.get("salaryPeriod") or "").lower())
        pay_raw = (
            f"{pay_min or ''}-{pay_max or ''} {currency or ''} {period or ''}"
        ).strip()
    types = raw.get("jobType")
    employment = ", ".join(map(str, types)) if isinstance(types, list) else ""
    return Job(
        source="jobicy",
        source_job_id=str(job_id),
        source_url=url,
        apply_url=url,
        title=title,
        title_normalized=normalize_title(title),
        company=company,
        company_normalized=normalize_company(company),
        employment_type=employment or None,
        seniority=infer_seniority(title),
        regions=location_regions(str(raw.get("jobGeo") or "")),
        pay_min=pay_min or None,
        pay_max=pay_max or None,
        currency=currency,
        pay_period=period,  # type: ignore[arg-type]
        pay_raw=pay_raw,
        posted_at=posted_at,
        first_seen_at=now.astimezone(UTC),
        last_seen_at=now.astimezone(UTC),
        description=_plain_text(str(raw.get("jobDescription") or "")),
    )


class JobicySource:
    name = "jobicy"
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
        """Make one request per query. The API is not paged here."""
        jobs: dict[str, Job] = {}
        stats = SourceStats()
        for query in queries:
            try:
                for job in self._fetch_query(query):
                    jobs.setdefault(job.source_job_id, job)
            except (SourceError, ValueError):
                stats.failed_queries += 1
        stats.requests = self._client.request_count
        stats.jobs = len(jobs)
        stats.http_statuses = dict(self._client.status_counts)
        return list(jobs.values()), stats

    def _fetch_query(self, query: str) -> list[Job]:
        filters = dict(parse_qsl(query))
        # Without this a mistyped query fetches the unfiltered feed.
        if not filters:
            raise SourceError("query has no parameters")
        params: dict[str, str | int] = {**filters, "count": PAGE_SIZE}
        body = self._client.get_json(URL, params)
        listings = body.get("jobs") if isinstance(body, dict) else None
        if not isinstance(listings, list):
            raise SourceError("response has no job list")
        now = self._now()
        jobs = []
        for raw in listings:
            try:
                job = map_listing(raw, now)
            except (ValueError, OverflowError):
                continue
            if job is not None:
                jobs.append(job)
        # A renamed field must not look like an empty day.
        if listings and not jobs:
            raise SourceError("no listing could be read")
        return jobs
