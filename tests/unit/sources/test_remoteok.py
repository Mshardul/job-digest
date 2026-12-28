from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from job_digest.sources.http import HttpClient
from job_digest.sources.remoteok import RemoteOkSource

FIXTURE = Path(__file__).parents[2] / "fixtures" / "remoteok" / "python.json"
NOW = datetime(2026, 12, 20, tzinfo=UTC)
QUERIES = ["tags=python", "tags=golang"]


def _source(
    body: str | None = None, fail_tag: str = "", urls: list | None = None
) -> RemoteOkSource:
    def handler(request: httpx.Request) -> httpx.Response:
        if urls is not None:
            urls.append(request.url)
        if fail_tag and request.url.params["tags"] == fail_tag:
            return httpx.Response(500)
        return httpx.Response(200, text=body or FIXTURE.read_text())

    client = HttpClient(
        user_agent="test",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _: None,
    )
    return RemoteOkSource(client=client, now=lambda: NOW)


def test_maps_fields() -> None:
    jobs = {job.source_job_id: job for job in _source().fetch(QUERIES, 3)}
    job = jobs["1"]
    assert (job.source, job.title, job.company) == (
        "remoteok",
        "Backend Engineer",
        "Example Co",
    )
    assert job.source_url == "https://example.test/remote-jobs/1"
    assert job.apply_url == job.source_url
    assert job.regions == ["India"]
    assert job.tags == ["python", "golang"]
    assert job.posted_at == datetime(2026, 12, 18, 10, tzinfo=UTC)
    assert (job.pay_min, job.pay_max) == (100000, 140000)
    assert (job.currency, job.pay_period) == ("USD", "year")
    assert job.pay_raw == "100000-140000 USD year"
    assert "<" not in job.description
    other = jobs["2"]
    assert other.company == "Example & Co"
    assert other.regions == []
    assert (other.pay_min, other.pay_raw, other.currency) == (None, None, None)


def test_skips_notice_and_bad_listings() -> None:
    jobs, stats = _source().fetch_with_stats(QUERIES, 3)
    assert [job.source_job_id for job in jobs] == ["1", "2"]
    assert stats.failed_queries == 0


def test_request() -> None:
    urls: list[httpx.URL] = []
    _source(urls=urls).fetch(QUERIES[:1], 3)
    assert str(urls[0]) == "https://remoteok.com/api?tags=python"


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"error": "x"}'])
def test_bad_response_counts_as_failure(body: str) -> None:
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert jobs == []
    assert stats.failed_queries == 1


def test_one_failed_query_keeps_the_others() -> None:
    jobs, stats = _source(fail_tag="golang").fetch_with_stats(QUERIES, 3)
    assert len(jobs) == 2
    assert stats.failed_queries == 1


def test_out_of_range_values_skip_only_that_listing() -> None:
    good = {
        "id": "9",
        "url": "https://example.test/9",
        "position": "Ok",
        "date": "2026-12-19T02:00:00+00:00",
    }
    listings = [
        good | {"id": "7", "salary_min": float("inf")},
        good | {"id": "8", "date": "0001-01-01T00:00:00+05:30"},
        good,
    ]
    body = json.dumps(listings)
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert [job.source_job_id for job in jobs] == ["9"]
    assert stats.failed_queries == 0


def test_listings_that_none_map_count_as_failure() -> None:
    listing = {"id": "9", "url": "https://example.test/9", "renamed": "x"}
    body = json.dumps([listing])
    jobs, stats = _source(body=body).fetch_with_stats(QUERIES[:1], 3)
    assert jobs == []
    assert stats.failed_queries == 1


def test_query_without_parameters_is_not_requested() -> None:
    urls: list[httpx.URL] = []
    jobs, stats = _source(urls=urls).fetch_with_stats(["golang"], 3)
    assert (jobs, urls, stats.failed_queries) == ([], [], 1)
