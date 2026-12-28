from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from job_digest.sources.http import HttpClient
from job_digest.sources.jobicy import JobicySource

FIXTURE = Path(__file__).parents[2] / "fixtures" / "jobicy" / "apac.json"
NOW = datetime(2026, 12, 20, tzinfo=UTC)
QUERIES = [
    "industry=engineering&geo=apac",
    "industry=engineering&geo=anywhere",
    "industry=engineering&geo=india",
]


def _source(
    body: str | None = None, fail_geo: str = "", urls: list | None = None
) -> JobicySource:
    def handler(request: httpx.Request) -> httpx.Response:
        if urls is not None:
            urls.append(request.url)
        if fail_geo and request.url.params["geo"] == fail_geo:
            return httpx.Response(500)
        return httpx.Response(200, text=body or FIXTURE.read_text())

    client = HttpClient(
        user_agent="test",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _: None,
    )
    return JobicySource(client=client, now=lambda: NOW)


def test_maps_fields() -> None:
    jobs = {job.source_job_id: job for job in _source().fetch(QUERIES[:1], 3)}
    job = jobs["1"]
    assert (job.source, job.title, job.company) == ("jobicy", "Lead, R&D", "Example Co")
    assert job.apply_url == job.source_url == "https://example.test/jobs/1"
    assert job.regions == ["APAC", "United States"]
    assert job.posted_at == datetime(2026, 12, 20, 2, tzinfo=UTC)
    assert (job.pay_min, job.pay_max) == (27, 30)
    assert (job.currency, job.pay_period) == ("USD", "hour")
    assert job.pay_raw == "27-30 USD hour"
    assert job.employment_type == "Full-Time"
    assert "<" not in job.description
    assert jobs["2"].regions == []
    assert jobs["2"].pay_raw is None
    assert jobs["2"].employment_type is None


def test_skips_bad_listings_and_dedupes_queries() -> None:
    jobs, stats = _source().fetch_with_stats(QUERIES, 3)
    assert [job.source_job_id for job in jobs] == ["1", "2"]
    assert stats.failed_queries == 0


def test_request_parameters() -> None:
    urls: list[httpx.URL] = []
    _source(urls=urls).fetch(QUERIES[:1], 3)
    assert urls[0].path == "/api/jobs"
    assert dict(urls[0].params) == {
        "count": "100",
        "industry": "engineering",
        "geo": "apac",
    }


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"error": "x"}', "[]"])
def test_bad_response_counts_as_failure(body: str) -> None:
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert jobs == []
    assert stats.failed_queries == 1


def test_one_failed_query_keeps_the_others() -> None:
    jobs, stats = _source(fail_geo="anywhere").fetch_with_stats(QUERIES, 3)
    assert len(jobs) == 2
    assert stats.failed_queries == 1


def test_out_of_range_values_skip_only_that_listing() -> None:
    good = {
        "id": "9",
        "url": "https://example.test/9",
        "jobTitle": "Ok",
        "pubDate": "2026-12-19T02:00:00+00:00",
    }
    listings = [
        good | {"id": "7", "salaryMin": float("inf")},
        good | {"id": "8", "pubDate": "0001-01-01T00:00:00+05:30"},
        good,
    ]
    body = json.dumps({"jobs": listings})
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert [job.source_job_id for job in jobs] == ["9"]
    assert stats.failed_queries == 0


def test_listings_that_none_map_count_as_failure() -> None:
    listing = {"id": "9", "url": "https://example.test/9", "renamed": "x"}
    body = json.dumps({"jobs": [listing]})
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert jobs == []
    assert stats.failed_queries == 1


def test_query_without_parameters_is_not_requested() -> None:
    urls: list[httpx.URL] = []
    jobs, stats = _source(urls=urls).fetch_with_stats(["golang"], 3)
    assert (jobs, urls, stats.failed_queries) == ([], [], 1)
