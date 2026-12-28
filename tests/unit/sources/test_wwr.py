from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx

from job_digest.sources.http import HttpClient
from job_digest.sources.wwr import WwrSource

FIXTURES = Path(__file__).parents[2] / "fixtures" / "wwr"
NOW = datetime(2026, 12, 20, tzinfo=UTC)
QUERIES = ["backend", "devops"]


def _source(backend: str | None = None, devops: int = 200) -> WwrSource:
    def handler(request: httpx.Request) -> httpx.Response:
        for part, name in (
            ("remote-programming-jobs", "programming"),
            ("all-other-remote-jobs", "other"),
        ):
            if part in str(request.url):
                text = (FIXTURES / f"{name}.rss").read_text()
                return httpx.Response(200, text=text)
        if "back-end" in str(request.url):
            body = backend
            if body is None:
                body = (FIXTURES / "backend.rss").read_text()
            return httpx.Response(200, text=body)
        return httpx.Response(devops, text=(FIXTURES / "devops.rss").read_text())

    client = HttpClient(
        user_agent="test",
        delay_seconds=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _: None,
    )
    return WwrSource(client=client, now=lambda: NOW)


def _by_slug(source: WwrSource) -> dict:
    jobs, _stats = source.fetch_with_stats(QUERIES, 3)
    return {job.source_url.rsplit("/", 1)[1]: job for job in jobs}


def test_maps_fields() -> None:
    job = _by_slug(_source())["anywhere"]
    assert (job.company, job.title, job.source) == (
        "Example Co",
        "Backend Engineer",
        "wwr",
    )
    assert job.apply_url == job.source_url
    assert job.posted_at == datetime(2026, 12, 18, 10, tzinfo=UTC)
    assert "<" not in job.description
    assert job.tags == ["Python", "Go"]
    assert job.employment_type == "Full-Time"


def test_maps_regions() -> None:
    jobs = _by_slug(_source())
    assert jobs["anywhere"].regions == []
    assert jobs["usa"].regions == ["United States"]
    assert jobs["asia"].regions == ["Asia"]


def test_splits_heading_on_first_colon_only() -> None:
    jobs = _by_slug(_source())
    assert (jobs["plain"].company, jobs["plain"].title) == ("", "Backend Developer")
    assert jobs["colons"].title == "Engineer: Platform"


def test_skips_undated_item_and_dedupes_across_feeds() -> None:
    jobs, _stats = _source().fetch_with_stats(QUERIES, 3)
    assert len(jobs) == 6


def test_one_failed_feed_keeps_the_other() -> None:
    jobs, stats = _source(devops=500).fetch_with_stats(QUERIES, 3)
    assert len(jobs) == 5
    assert stats.failed_queries == 1


def test_non_feed_response_counts_as_failure() -> None:
    jobs, stats = _source(backend="<html>blocked</html>").fetch_with_stats(
        ["backend"], 3
    )
    assert jobs == []
    assert stats.failed_queries == 1


def test_empty_feed_is_not_a_failure() -> None:
    empty = '<rss version="2.0"><channel><title>x</title></channel></rss>'
    jobs, stats = _source(backend=empty).fetch_with_stats(["backend"], 3)
    assert jobs == []
    assert stats.failed_queries == 0


def test_reads_programming_and_other_feeds() -> None:
    jobs, stats = _source().fetch_with_stats(["programming", "other"], 3)
    slugs = {job.source_url.rsplit("/", 1)[1] for job in jobs}
    assert slugs == {"programming-item", "other-item"}
    assert stats.failed_queries == 0
