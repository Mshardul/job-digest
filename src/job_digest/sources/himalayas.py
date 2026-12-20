"""Himalayas job source adapter."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from job_digest.models.job import Job
from job_digest.processing.normalize import (
    infer_seniority,
    normalize_company,
    normalize_title,
)
from job_digest.sources.http import HttpClient, SourceError

SEARCH_URL = "https://himalayas.app/jobs/api/search"
PAY_PERIODS = {
    "annual": "year",
    "yearly": "year",
    "year": "year",
    "monthly": "month",
    "month": "month",
    "hourly": "hour",
    "hour": "hour",
}
TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class SourceStats:
    requests: int = 0
    jobs: int = 0
    failed_queries: int = 0
    http_statuses: dict[str, int] = field(default_factory=dict)


def _plain_text(value: str) -> str:
    text = TAG_RE.sub(" ", value)
    return " ".join(html.unescape(text).split())


def _pay_period(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    return PAY_PERIODS.get(value.lower())


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def _regions(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    regions = [str(item) for item in raw if str(item).strip()]
    if not regions:
        return ["Worldwide"]
    return regions


def _timezone(raw: object) -> str | None:
    if not isinstance(raw, list) or not raw:
        return None
    return ",".join(str(item) for item in raw)


def _seniority(raw: object, title: str) -> str | None:
    if isinstance(raw, list) and raw:
        first = str(raw[0]).strip()
        if first:
            return first
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return infer_seniority(title)


def map_job(raw: dict[str, Any], now: datetime) -> Job:
    title = str(raw.get("title") or "")
    company = str(raw.get("companyName") or "")
    guid = str(raw.get("guid") or "")
    apply_url = str(raw.get("applicationLink") or guid)
    posted = raw.get("pubDate")
    posted_at = (
        datetime.fromtimestamp(int(posted), tz=UTC)
        if isinstance(posted, int | float)
        else now
    )
    min_salary = _as_int(raw.get("minSalary"))
    max_salary = _as_int(raw.get("maxSalary"))
    currency = raw.get("currency")
    period = _pay_period(raw.get("salaryPeriod"))
    pay_raw = None
    if min_salary is not None or max_salary is not None:
        pay_raw = (
            f"{min_salary or ''}-{max_salary or ''} {currency or ''} {period or ''}"
        ).strip()
    categories = raw.get("categories")
    tags = [str(item) for item in categories] if isinstance(categories, list) else []
    employment = raw.get("employmentType")
    return Job(
        source="himalayas",
        source_job_id=guid,
        source_url=guid,
        apply_url=apply_url,
        title=title,
        title_normalized=normalize_title(title),
        company=company,
        company_normalized=normalize_company(company),
        employment_type=str(employment) if employment else None,
        seniority=_seniority(raw.get("seniority"), title),
        regions=_regions(raw.get("locationRestrictions")),
        timezone_restriction=_timezone(raw.get("timezoneRestrictions")),
        pay_min=min_salary,
        pay_max=max_salary,
        currency=str(currency) if currency else None,
        pay_period=period,  # type: ignore[arg-type]
        pay_raw=pay_raw,
        posted_at=posted_at,
        first_seen_at=now,
        last_seen_at=now,
        description=_plain_text(str(raw.get("description") or "")),
        tags=tags,
        also_on=[],
    )


class HimalayasSource:
    name = "himalayas"
    complete_feed = False

    def __init__(
        self,
        client: HttpClient,
        is_known: Callable[[str], bool],
        now: Callable[[], datetime],
    ) -> None:
        self._client = client
        self._is_known = is_known
        self._now = now

    def fetch(self, queries: list[str], max_pages: int) -> Iterable[Job]:
        jobs, _stats = self.fetch_with_stats(queries, max_pages)
        return jobs

    def fetch_with_stats(
        self,
        queries: list[str],
        max_pages: int,
        on_page: Callable[[list[Job]], None] | None = None,
    ) -> tuple[list[Job], SourceStats]:
        jobs: list[Job] = []
        seen: set[str] = set()
        stats = SourceStats()
        start_requests = self._client.request_count
        start_statuses = dict(self._client.status_counts)

        for query in queries:
            try:
                jobs.extend(self._fetch_query(query, max_pages, seen, on_page))
            except SourceError:
                stats.failed_queries += 1

        stats.requests = self._client.request_count - start_requests
        stats.jobs = len(jobs)
        stats.http_statuses = {
            status: count - start_statuses.get(status, 0)
            for status, count in self._client.status_counts.items()
            if count - start_statuses.get(status, 0)
        }
        return jobs, stats

    def _fetch_query(
        self,
        query: str,
        max_pages: int,
        seen: set[str],
        on_page: Callable[[list[Job]], None] | None = None,
    ) -> list[Job]:
        collected: list[Job] = []
        now = self._now()
        for page in range(1, max_pages + 1):
            payload = self._client.get_json(
                SEARCH_URL,
                {"q": query, "sort": "recent", "page": page},
            )
            raw_jobs = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(raw_jobs, list) or not raw_jobs:
                break
            page_jobs: list[Job] = []
            saw_known = False
            for raw in raw_jobs:
                if not isinstance(raw, dict):
                    continue
                job = map_job(raw, now)
                if job.source_job_id in seen:
                    continue
                seen.add(job.source_job_id)
                page_jobs.append(job)
                if self._is_known(job.source_job_id):
                    saw_known = True
            collected.extend(page_jobs)
            if on_page is not None and page_jobs:
                on_page(page_jobs)
            if saw_known:
                break
        return collected
