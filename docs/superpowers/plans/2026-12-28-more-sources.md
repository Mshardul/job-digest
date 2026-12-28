---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# More Remote Job Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Jobicy, RemoteOK and two more We Work Remotely feeds, without the same job reaching one email twice.

**Architecture:** Two new adapters behind the existing `Source` protocol, wired in `cli._build_sources`. WWR gains two feed keys. The cross-source skip in `processing/dedupe.py` also covers copies that arrive in the same run.

**Tech Stack:** Python 3.12, httpx through `HttpClient`, pydantic `Job`, pytest with `httpx.MockTransport`.

**Spec:** [docs/superpowers/specs/2026-12-28-more-sources-design.md](../specs/2026-12-28-more-sources-design.md)

## Global Constraints

- No new dependency, setting name or schema change. `Job.source` already allows `jobicy` and `remoteok`.
- No live API calls in tests. Fixtures are hand-written, with `Example Co` style names and `example.test` URLs.
- Logs carry counts only.
- `complete_feed = False` for both new adapters.
- A listing with no id, URL or date is skipped, never fatal.
- SPEC changes land with the code they describe. Comments say why, and never cite plans or doc sections.
- No git commits, pushes or branch changes: each task ends with the owner's review.

## Review Focus

1. A source answers with an HTML block page or an unexpected shape: that query counts as failed, the run goes on.
2. One listing is malformed (not an object, unreadable date): it is skipped, the others are kept.
3. Titles and company names with HTML entities (`R&amp;D`): shown and matched as `R&D`.
4. RemoteOK places with stray spaces or trailing commas (`"Chennai, "`): still eligible for India.
5. The same job returned by two queries of one source: stored once.

---

### Task 1: Skip same-run copies

**Files:**
- Modify: `src/job_digest/processing/dedupe.py`
- Modify: `docs/SPEC.md` (§5.4)
- Test: `tests/unit/processing/test_dedupe.py`

**Interfaces:**
- Produces: `drop_cross_source_duplicates` keeps its signature.

- [ ] **Step 1: Write the failing tests**

```python
def test_keeps_best_of_same_run_copies_from_other_sources() -> None:
    scored = [_scored("wwr", "w", fit=60), _scored("jobicy", "j", fit=80)]
    assert _ids(scored) == ["j"]


def test_same_run_tie_keeps_the_first() -> None:
    assert _ids([_scored("remoteok", "r"), _scored("wwr", "w")]) == ["r"]


def test_keeps_every_copy_from_the_winning_source() -> None:
    scored = [_scored("wwr", "a"), _scored("wwr", "b"), _scored("jobicy", "j", fit=50)]
    assert _ids(scored) == ["a", "b"]
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/processing/test_dedupe.py -v`. Expected: the three new tests FAIL.
- [ ] **Step 3: Implement.** For each key, among non-Himalayas jobs with `fit >= min_fit` that survive the sent check, find the one with the highest `(score, fit)`, first on a tie. Drop surviving non-Himalayas jobs with that key from a different source than the winner. Existing rules are unchanged.
- [ ] **Step 4: Run** the same command. Expected: all PASS.
- [ ] **Step 5:** In SPEC §5.4, state what the digest does today in the present tense: a copy from another source is left out if it was already sent or Himalayas lists it; among other sources' copies in one run, the highest-scoring one is kept; copies from one source are never matched. Keep the richest-copy and `also_on` text as agreed behavior, and report to the owner that it is not built.
- [ ] **Step 6:** Owner review.

### Task 2: Jobicy adapter

**Files:**
- Create: `src/job_digest/sources/jobicy.py`, `tests/unit/sources/test_jobicy.py`, `tests/fixtures/jobicy/apac.json`
- Modify: `src/job_digest/processing/normalize.py`, `src/job_digest/config/settings.py`, `src/job_digest/sources/__init__.py`, `src/job_digest/cli.py` (`_build_sources`), `docs/SPEC.md` (§4, §4.1, §4.5)
- Test: also `tests/unit/processing/test_normalize.py`, `tests/unit/config/test_settings.py`, `tests/unit/test_cli_run.py`

**Interfaces:**
- Produces: `location_regions(text: str) -> list[str]` in `normalize.py`.
- Produces: `JobicySource(client: HttpClient, now: Callable[[], datetime])` with `name = "jobicy"`, `fetch(queries, max_pages)` and `fetch_with_stats(queries, max_pages) -> tuple[list[Job], SourceStats]`, shaped like `WwrSource`.
- Query strings use `&`, because the env override splits on commas: `industry=engineering&geo=apac`, `...&geo=anywhere`, `...&geo=india`.

- [ ] **Step 1: Write the failing location test**

```python
def test_location_regions() -> None:
    assert location_regions("Chennai, ") == ["India"]
    assert location_regions("Bengaluru, Karnataka, India") == ["India", "Karnataka"]
    assert location_regions("APAC,  EMEA,  USA") == ["APAC", "EMEA", "United States"]
    assert location_regions("Toronto") == ["Toronto"]
    assert location_regions("Anywhere") == []
    assert location_regions("Remote, Worldwide") == []
    assert location_regions("") == []
```

- [ ] **Step 2: Implement `location_regions`.** Split on `,`, `/` and `|`; strip spaces and dots; drop empty parts and `ANYWHERE_WORDS`; map `CITIES_IN_INDIA` to `India`, else `REGION_NAMES.get(part.lower(), part)`; no duplicates. `title_regions` is unchanged.
- [ ] **Step 3: Write the fixture** `apac.json`: `{"jobs": [...]}` with fields `id` (int), `url`, `jobTitle`, `companyName`, `jobType` (list), `jobLevel`, `jobGeo`, `jobDescription` (HTML), `pubDate` (`2026-12-20T02:00:00+00:00`), `salaryMin`, `salaryMax`, `salaryCurrency`, `salaryPeriod`. Four listings: a paid `APAC,  USA` one titled `Lead, R&amp;D`; an `Anywhere` one with no salary; one with no `url`; one with `pubDate` `"soon"`. Plus one non-object entry `"x"`.
- [ ] **Step 4: Write the failing adapter tests**, with a `_source(body=..., status=200)` helper like `test_wwr.py` that records request URLs

```python
def test_maps_fields() -> None:
    job = jobs["1"]
    assert (job.source, job.title, job.company) == ("jobicy", "Lead, R&D", "Example Co")
    assert job.apply_url == job.source_url == "https://example.test/jobs/1"
    assert job.regions == ["APAC", "United States"]
    assert job.posted_at == datetime(2026, 12, 20, 2, tzinfo=UTC)
    assert (job.pay_min, job.pay_max, job.currency, job.pay_period) == (
        27,
        30,
        "USD",
        "hour",
    )
    assert job.pay_raw == "27-30 USD hour"
    assert "<" not in job.description
    assert jobs["2"].regions == [] and jobs["2"].pay_raw is None


def test_skips_bad_listings_and_dedupes_queries() -> None:
    jobs, stats = source.fetch_with_stats(QUERIES, 3)  # same body for all three
    assert len(jobs) == 2 and stats.failed_queries == 0


def test_request_parameters() -> None:
    assert dict(urls[0].params) == {
        "count": "100",
        "industry": "engineering",
        "geo": "apac",
    }
    assert urls[0].path == "/api/jobs"


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"error": "x"}', "[]"])
def test_bad_response_counts_as_failure(body: str) -> None:
    assert jobs == [] and stats.failed_queries == 1
```

Add a test that HTTP 500 on one query keeps the other queries' jobs and counts one failure.

- [ ] **Step 5: Run** `uv run pytest tests/unit/sources/test_jobicy.py tests/unit/processing/test_normalize.py -v`. Expected: FAIL.
- [ ] **Step 6: Implement `jobicy.py`.** `GET https://jobicy.com/api/jobs` with `dict(parse_qsl(query))` plus `count=100`, one request per query. Catch `SourceError` and `ValueError` (not JSON); a body without a `jobs` list is a failure. `source_job_id` = `str(id)`. `html.unescape` on title and company. Regions from `location_regions(jobGeo)`. Pay period: `hourly`→`hour`, `monthly`→`month`, `yearly` or `annual`→`year`, else none. `employment_type` = `jobType` joined with `, `. Seniority from `infer_seniority(title)`. Plain text and stats as in `wwr.py`.
- [ ] **Step 7: Run** the same command. Expected: PASS.
- [ ] **Step 8: Wire it.** Settings default queries to the three strings above; `register_source("jobicy", ...)`; a `jobicy` branch in `_build_sources`. Update the queries assertion in `test_settings.py`, and in `test_cli_run.py` assert `jobicy` is built unless `JOB_DIGEST_JOBICY_ENABLED=false`.
- [ ] **Step 9: Update SPEC.** §4 row: endpoint `/api/jobs`, three queries, 3 requests a day. §4.1: the Jobicy findings from the design. §4.5: `jobGeo` is split on commas, `Anywhere` means worldwide, Indian cities map to India.
- [ ] **Step 10: Run** `uv run pytest`. Expected: PASS. Then owner review.

### Task 3: RemoteOK adapter

**Files:**
- Create: `src/job_digest/sources/remoteok.py`, `tests/unit/sources/test_remoteok.py`, `tests/fixtures/remoteok/python.json`
- Modify: `src/job_digest/config/settings.py`, `src/job_digest/sources/__init__.py`, `src/job_digest/cli.py`, `docs/SPEC.md` (§4, §4.1, §4.5)
- Test: also `tests/unit/config/test_settings.py`, `tests/unit/test_cli_run.py`

**Interfaces:**
- Consumes: `location_regions` (Task 2).
- Produces: `RemoteOkSource(client, now)` with `name = "remoteok"` and the same methods as `JobicySource`.

- [ ] **Step 1: Write the fixture:** a top-level array. First element `{"legal": "terms"}`. Then listings with `id` (string), `date`, `company`, `position`, `tags` (list), `description`, `location`, `url`, `apply_url`, `salary_min`, `salary_max`: one paid in `"Chennai, "`; one with empty `location` and salaries `0`; one with no `url`; one with `date` `""`; one non-object entry.
- [ ] **Step 2: Write the failing tests**

```python
def test_maps_fields() -> None:
    job = jobs["1"]
    assert (job.source, job.title, job.company) == (
        "remoteok",
        "Backend Engineer",
        "Example Co",
    )
    assert job.source_url == "https://example.test/remote-jobs/1"
    assert job.regions == ["India"]
    assert job.tags == ["python", "golang"]
    assert (job.pay_min, job.pay_max, job.currency, job.pay_period) == (
        100000,
        140000,
        "USD",
        "year",
    )
    assert jobs["2"].regions == []
    assert (jobs["2"].pay_min, jobs["2"].pay_raw, jobs["2"].currency) == (
        None,
        None,
        None,
    )


def test_skips_notice_and_bad_listings() -> None:
    jobs, stats = source.fetch_with_stats(["tags=python", "tags=golang"], 3)
    assert len(jobs) == 2 and stats.failed_queries == 0


def test_request() -> None:
    assert str(urls[0]) == "https://remoteok.com/api?tags=python"


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"error": "x"}'])
def test_bad_response_counts_as_failure(body: str) -> None:
    assert jobs == [] and stats.failed_queries == 1
```

- [ ] **Step 3: Run** `uv run pytest tests/unit/sources/test_remoteok.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement.** `GET https://remoteok.com/api` with `dict(parse_qsl(query))`. A body that is not a list is a failure; entries with a `legal` key are skipped. `apply_url` = `apply_url` or `url`. Salary 0 is none; when present, currency `USD` and period `year` (RemoteOK quotes annual USD and sends neither). `pay_raw` in the same format as Jobicy. Unescape title and company.
- [ ] **Step 5: Run** the same command. Expected: PASS.
- [ ] **Step 6: Wire it.** Default queries `tags=python`, `tags=golang`, `tags=backend`; registry; `_build_sources` branch; settings and CLI tests as in Task 2.
- [ ] **Step 7: Update SPEC.** §4 row: three queries, 3 requests a day, about 10 to 25 jobs per tag. §4.1: the RemoteOK findings from the design. §4.5: the location rule, empty meaning unknown.
- [ ] **Step 8: Run** `uv run pytest`. Expected: PASS. Then owner review.

### Task 4: WWR feeds and project docs

**Files:**
- Modify: `src/job_digest/sources/wwr.py` (`FEEDS`), `src/job_digest/config/settings.py`, `docs/SPEC.md`, `docs/PLAN.md`, `docs/DECISIONS.md`, `README.md`
- Create: `tests/fixtures/wwr/programming.rss`, `tests/fixtures/wwr/other.rss`
- Test: `tests/unit/sources/test_wwr.py`, `tests/unit/config/test_settings.py`

**Interfaces:**
- Produces: feed keys `programming` and `other`.

- [ ] **Step 1: Write one-item fixtures** in the shape of `devops.rss`, with links ending `/programming-item` and `/other-item`.
- [ ] **Step 2: Write the failing test.** The `_source` handler picks the fixture by URL (`remote-programming-jobs`, `all-other-remote-jobs`).

```python
def test_reads_programming_and_other_feeds() -> None:
    jobs, stats = _source().fetch_with_stats(["programming", "other"], 3)
    assert {job.source_url.rsplit("/", 1)[1] for job in jobs} == {
        "programming-item",
        "other-item",
    }
    assert stats.failed_queries == 0
```

Update the settings assertion to `["backend", "devops", "programming", "other"]`.

- [ ] **Step 3: Run** `uv run pytest tests/unit/sources/test_wwr.py tests/unit/config/test_settings.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement.** Add `https://weworkremotely.com/categories/remote-programming-jobs.rss` and `https://weworkremotely.com/categories/all-other-remote-jobs.rss` to `FEEDS`, and both keys to the default queries.
- [ ] **Step 5: Run** the same command. Expected: PASS.
- [ ] **Step 6: Update docs.** SPEC §4: four WWR feeds, 4 requests a day, and the sentence about "two feeds"; §4.1: the WWR counts from the design. PLAN: delete the "Jobicy and RemoteOK" item and the RemoteOK open question, renumber. DECISIONS: add `## 2026-12-28 — Add Jobicy and RemoteOK before the dedupe merge` with "More jobs is the current need; same-run copy skipping covers duplicates until the merge lands." README env table: add `JOB_DIGEST_JOBICY_ENABLED=false` and `JOB_DIGEST_REMOTEOK_ENABLED=false`.
- [ ] **Step 7: Run every check.** `uv run ruff format --check . && uv run ruff check . && uv run mypy src && uv run pytest && python3 scripts/check_docs.py`. Expected: all pass.
- [ ] **Step 8:** Owner review. Suggest the owner try `DATABASE_URL=sqlite:////tmp/try.db make dry-run` and check the per-source counts.
