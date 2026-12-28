from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from job_digest.sources.himalayas import HimalayasSource
from job_digest.sources.http import HttpClient

FIXTURES = Path("tests/fixtures/himalayas")
NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)


def _load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _source(
    handler: httpx.MockTransport | object, known: set[str] | None = None
) -> HimalayasSource:
    client = HttpClient(
        user_agent="JobDigest/0.1",
        delay_seconds=0,
        transport=handler
        if isinstance(handler, httpx.BaseTransport)
        else httpx.MockTransport(handler),  # type: ignore[arg-type]
        sleeper=lambda _seconds: None,
    )
    known_ids = known or set()
    return HimalayasSource(
        client=client,
        is_known=lambda source_job_id: source_job_id in known_ids,
        now=lambda: NOW,
    )


def test_maps_fields_to_job() -> None:
    payload = _load("page_full.json")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    jobs = list(_source(handler).fetch(["backend engineer"], max_pages=1))
    job = next(
        item for item in jobs if item.source_job_id.endswith("northwind-senior-backend")
    )
    assert job.source == "himalayas"
    assert job.source_url == "https://example.test/jobs/northwind-senior-backend"
    assert job.apply_url == "https://example.test/apply/northwind-senior-backend"
    assert job.pay_period == "year"
    assert job.posted_at == datetime.fromtimestamp(1797727797, tz=UTC)
    assert job.tags == ["Backend", "Python"]
    assert job.regions == ["Worldwide"]
    assert job.company_normalized == "northwind labs"
    assert "Python" in job.description
    unpaid = next(item for item in jobs if item.company == "Fabrikam")
    assert unpaid.pay_min is None
    hourly = next(item for item in jobs if item.company == "Contoso India")
    assert hourly.pay_period == "hour"
    assert hourly.regions == ["India"]


def test_stops_paging_when_page_has_known_job() -> None:
    pages = {
        "1": _load("page_full.json"),
        "2": _load("page_partial.json"),
    }
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested.append(page)
        return httpx.Response(200, json=pages[page])

    known = {"https://example.test/jobs/fabrikam-backend"}
    jobs = list(_source(handler, known).fetch(["backend engineer"], max_pages=3))
    assert requested == ["1"]
    assert len(jobs) == 3


def test_respects_max_pages() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested.append(page)
        if page == "1":
            return httpx.Response(200, json=_load("page_full.json"))
        return httpx.Response(200, json=_load("page_partial.json"))

    list(_source(handler).fetch(["backend engineer"], max_pages=2))
    assert requested == ["1", "2"]


def test_failed_query_does_not_stop_others() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params.get("q")
        if query == "python":
            return httpx.Response(500, json={"error": "nope"})
        return httpx.Response(200, json=_load("page_full.json"))

    source = _source(handler)
    jobs, stats = source.fetch_with_stats(["python", "tech lead"], max_pages=1)
    assert stats.failed_queries == 1
    assert len(jobs) == 3
    assert stats.jobs == 3


def test_empty_page_stops() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested.append(page)
        if page == "1":
            return httpx.Response(200, json=_load("page_full.json"))
        return httpx.Response(200, json=_load("page_empty.json"))

    jobs = list(_source(handler).fetch(["backend engineer"], max_pages=3))
    assert requested == ["1", "2"]
    assert len(jobs) == 3


def test_skips_blank_guid_and_missing_pubdate() -> None:
    payload = _load("page_full.json")
    jobs = payload["jobs"]
    assert isinstance(jobs, list)
    blank = dict(jobs[0])
    blank["guid"] = ""
    missing_date = dict(jobs[1])
    missing_date.pop("pubDate")
    payload["jobs"] = [blank, missing_date, jobs[2]]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    fetched = list(_source(handler).fetch(["backend engineer"], max_pages=1))
    assert len(fetched) == 1
    assert fetched[0].company == "Fabrikam"


def test_parallel_queries_share_one_request_count_sequence() -> None:
    import logging

    payload = _load("page_full.json")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    from job_digest.sources.http import RequestCounter

    counter = RequestCounter()

    def make_client() -> HttpClient:
        return HttpClient(
            user_agent="JobDigest/0.1",
            delay_seconds=0,
            transport=httpx.MockTransport(handler),
            sleeper=lambda _seconds: None,
            request_counter=counter,
        )

    source = HimalayasSource(
        client=make_client(),
        client_factory=make_client,
        is_known=lambda _source_job_id: False,
        now=lambda: NOW,
        max_workers=3,
    )
    records: list[str] = []
    stream_handler = logging.Handler()

    def emit(record: logging.LogRecord) -> None:
        records.append(record.getMessage())

    stream_handler.emit = emit  # type: ignore[method-assign]
    log = logging.getLogger("job_digest.sources.http")
    log.addHandler(stream_handler)
    log.setLevel(logging.INFO)
    try:
        source.fetch_with_stats(["backend engineer", "tech lead"], max_pages=1)
    finally:
        log.removeHandler(stream_handler)
    started = [
        line
        for line in records
        if line.startswith("http request ") and "attempt" in line
    ]
    assert started == [
        "http request 1 attempt 1 to himalayas.app",
        "http request 2 attempt 1 to himalayas.app",
    ] or started == [
        "http request 2 attempt 1 to himalayas.app",
        "http request 1 attempt 1 to himalayas.app",
    ]


def test_distinct_queries_can_run_concurrently() -> None:
    import threading

    in_flight = 0
    max_in_flight = 0
    lock = threading.Lock()
    barrier = threading.Barrier(2, timeout=2)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_in_flight
        with lock:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
        try:
            barrier.wait()
        finally:
            with lock:
                in_flight -= 1
        return httpx.Response(200, json=_load("page_full.json"))

    source = _source(handler)
    jobs, stats = source.fetch_with_stats(
        ["backend engineer", "tech lead"],
        max_pages=1,
    )
    assert max_in_flight >= 2
    assert stats.failed_queries == 0
    assert len(jobs) >= 3


def test_on_page_receives_each_fetched_page() -> None:
    requested: list[str] = []
    pages: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested.append(page)
        if page == "1":
            return httpx.Response(200, json=_load("page_full.json"))
        return httpx.Response(200, json=_load("page_partial.json"))

    source = _source(handler)
    jobs, _stats = source.fetch_with_stats(
        ["backend engineer"],
        max_pages=2,
        on_page=lambda _query, page_jobs: pages.append(len(page_jobs)),
    )
    assert requested == ["1", "2"]
    assert pages == [3, 1]
    assert len(jobs) == 4


def test_country_in_query_becomes_a_parameter() -> None:
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        seen.append((params["q"], params.get("country")))
        return httpx.Response(200, json={"jobs": []})

    _source(handler).fetch_with_stats(["tech lead|country=India"], 1)
    assert seen == [("tech lead", "India")]


def test_records_per_query_stats() -> None:
    def item(name: str) -> dict[str, object]:
        return {"guid": name, "pubDate": 1797727797, "title": name}

    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params["q"]
        if query == "c":
            return httpx.Response(500)
        names = ["shared", f"only-{query}"]
        return httpx.Response(200, json={"jobs": [item(n) for n in names]})

    source = _source(handler)
    # One worker, as the command runs it; threads would share the request count.
    source._max_workers = 1
    _jobs, stats = source.fetch_with_stats(["a", "b", "c"], 1)
    assert stats.queries["a"].job_ids == ["shared", "only-a"]
    assert stats.queries["a"].requests == 1
    assert stats.queries["a"].failed is False
    assert stats.queries["c"].failed is True
    assert stats.queries["c"].requests >= 1
    assert stats.queries["c"].job_ids == []
