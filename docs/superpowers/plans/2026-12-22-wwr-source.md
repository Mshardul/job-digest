# We Work Remotely Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add We Work Remotely (WWR) as a second job source.

**Architecture:** A `WwrSource` adapter reads two RSS feeds and maps items to `Job`. The pipeline already links a non-Himalayas source's common queries to every profile, so linking needs no change. A small cross-source duplicate filter runs on scored jobs before selection.

**Tech Stack:** Python 3.12, httpx, feedparser, pydantic, SQLAlchemy, pytest.

**Spec:** [docs/superpowers/specs/2026-12-22-wwr-source-design.md](../specs/2026-12-22-wwr-source-design.md). `docs/SPEC.md` wins on any conflict.

## Global Constraints

- No new dependency. No paid service.
- No live API calls in tests. Fixtures are made up, with `example.test` URLs.
- Logs carry counts only, never job content.
- No dialect-specific SQL. No schema change, so no Alembic migration.
- Two WWR requests per run, with the shared User-Agent and a 1–2 second delay.
- Before review: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`, `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pre-commit run --all-files`.
- The user commits and pushes. Commit steps below mean: stop and hand them the command.

## Review Focus

1. "Asia Only" listing, profile lists only "APAC" or a country: excluded unless `eligible_regions` contains "Asia". Task 2 pins the mapped value; tell the user.
2. Heading without "Company: ": company is empty, title is the whole heading, and the job is never treated as a duplicate (Tasks 2, 4).
3. Title containing a second colon: split on the first ": " only (Task 2).
4. One feed fails and the other works: keep the good jobs, count one failed query (Task 2).
5. A 200 response that is not a feed (block page): counts as a failed query, not as zero jobs (Task 2).

---

### Task 1: Text requests in the HTTP client

**Files:** Modify `src/job_digest/sources/http.py`; test `tests/unit/sources/test_http.py`.

**Interfaces:** Produces `HttpClient.get_text(url: str, accept: str) -> str`. `get_json` keeps its signature and behaviour.

- [ ] **Step 1:** Write failing tests with `httpx.MockTransport` and `sleeper=lambda _: None`:
  - `test_get_text_returns_body_and_sends_accept`: returns `"<rss/>"`; the request's `Accept` header equals the argument.
  - `test_get_text_retries_on_429`: 429 then 200 gives the body, `request_count == 2`.
  - `test_get_text_follows_redirect`: 301 to a second URL returns that URL's body.
- [ ] **Step 2:** `uv run pytest tests/unit/sources/test_http.py` — new tests FAIL (no `get_text`).
- [ ] **Step 3:** Move the retry loop into a private method returning `httpx.Response`; `get_json` and `get_text` call it. Redirects are followed for `get_text` only.
- [ ] **Step 4:** Same command — PASS, old tests included.

### Task 2: WWR adapter

**Files:** Create `src/job_digest/sources/wwr.py`, `tests/fixtures/wwr/backend.rss`, `tests/fixtures/wwr/devops.rss`, `tests/unit/sources/test_wwr.py`.

**Interfaces:**
- Consumes: `HttpClient.get_text`, `SourceStats` and `_plain_text` from `sources/himalayas.py`.
- Produces: `WwrSource(client: HttpClient, now: Callable[[], datetime])` with `name = "wwr"`, `complete_feed = False`, `fetch(queries: list[str], max_pages: int) -> Iterable[Job]`, `fetch_with_stats(queries: list[str], max_pages: int) -> tuple[list[Job], SourceStats]`.
- `FEEDS = {"backend": "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss", "devops": "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"}`. Queries are these keys. `max_pages` is ignored.

Item mapping: `title` "Company: Title" → `company`, `title` (plus the normalized forms); `guid` or else `link` → `source_job_id`; `link` → `source_url` and `apply_url`; `pubDate` → `posted_at`; `description` → plain text; `type` → `employment_type`; `skills`, split on commas → `tags`. Skip an item with no link or no parsable date. The feed's `country` and `state` are ignored.

Region mapping: `"Anywhere in the World"` → `[]` (same meaning as an empty Himalayas list); `"USA Only"` → `["United States"]`; `"UK Only"` → `["United Kingdom"]`; any other `"X Only"` → `["X"]`; anything else → `[value]`; missing → `[]`.

- [ ] **Step 1:** Write fixtures (each item invented): anywhere, "USA Only", "Asia Only", heading with no colon, heading with two colons, item without a date, and one `guid` present in both feeds.
- [ ] **Step 2:** Write failing tests:
  - `test_maps_fields`: `company == "Example Co"`, `title == "Backend Engineer"`, `source == "wwr"`, `apply_url == source_url`, `posted_at.tzinfo` is UTC, description has no `<`.
  - `test_maps_regions`: `[]`, `["United States"]`, `["Asia"]`.
  - `test_heading_without_colon`: `company == ""`, title is the whole heading.
  - `test_splits_on_first_colon_only`: `"Example Co: Engineer: Platform"` → title `"Engineer: Platform"`.
  - `test_skips_undated_item_and_dedupes_guid`: the shared `guid` appears once.
  - `test_one_failed_feed_keeps_the_other`: devops returns 500 → backend jobs returned, `stats.failed_queries == 1`.
  - `test_non_feed_response_counts_as_failure`: body `"<html>blocked</html>"` → `failed_queries == 1`, no jobs.
  - `test_empty_feed_is_not_a_failure`: valid channel with no items → `failed_queries == 0`.
- [ ] **Step 3:** `uv run pytest tests/unit/sources/test_wwr.py` — FAIL (module missing).
- [ ] **Step 4:** Implement with `feedparser.parse(text)` (`# type: ignore[import-untyped]` on the import). A result with no `version` is a non-feed: raise `SourceError`. Fill `SourceStats` requests, jobs, failed_queries and http_statuses.
- [ ] **Step 5:** Same command — PASS.

### Task 3: Wire WWR into the run

**Files:** Modify `src/job_digest/sources/__init__.py`, `src/job_digest/cli.py` (`_build_sources`), `src/job_digest/renderers/compact.py`; tests `tests/unit/test_cli_run.py`, `tests/unit/test_pipeline.py`, and the renderer test.

**Interfaces:** Consumes `WwrSource`. Produces registry entry `register_source("wwr", WwrSource, set())`.

- [ ] **Step 1:** Write failing tests:
  - `test_build_sources_includes_wwr`: names are `["himalayas", "wwr"]` with default settings; with `JOB_DIGEST_WWR_ENABLED=false` only `["himalayas"]`.
  - `test_wwr_jobs_link_to_every_profile`: run the pipeline with a fake source named `wwr` and two profiles; both profiles' candidates include its job.
  - Renderer: a `wwr` job line contains `via We Work Remotely`.
- [ ] **Step 2:** Run them — build and renderer tests FAIL; the linking test may already pass, which confirms no pipeline change is needed.
- [ ] **Step 3:** Register the source. In `_build_sources`, build each enabled source by name; `WwrSource` gets an `HttpClient` with the same User-Agent and `random.uniform(1.0, 2.0)` delay, exposed as `_client` so the run closes it. Change the `wwr` label.
- [ ] **Step 4:** `uv run pytest` — PASS.

### Task 4: Skip cross-source duplicates

**Files:** Create `src/job_digest/processing/dedupe.py`, `tests/unit/processing/test_dedupe.py`; modify `storage/base.py`, `storage/sqlalchemy_store.py`, `pipeline.py`, `tests/integration/storage_contract.py`, `test_sqlite.py`, `test_postgres.py`, `tests/unit/test_pipeline.py`.

**Interfaces:**
- Produces: `Storage.sent_job_keys(user_id: str, profile_id: str) -> set[tuple[str, str, str]]` of `(source, company_normalized, title_normalized)`, using a portable join of `sent_history` and `jobs`.
- Produces: `drop_cross_source_duplicates(scored: list[tuple[Job, ScoreResult]], sent_keys: set[tuple[str, str, str]], min_fit: int) -> list[tuple[Job, ScoreResult]]`.

Rules: two jobs match when company and title normalized forms are both non-empty and equal, and their sources differ. Drop a job that matches a sent key. Drop a non-Himalayas job that matches a Himalayas job in `scored` whose `fit >= min_fit`. Jobs from the same source are never dropped by this.

- [ ] **Step 1:** Write failing tests:
  - `test_drops_wwr_copy_of_himalayas_job`
  - `test_drops_job_already_sent_from_other_source` (both directions)
  - `test_keeps_wwr_job_when_himalayas_copy_is_below_min_fit`
  - `test_keeps_same_source_matches`
  - `test_never_matches_empty_company`
  - `assert_sent_job_keys_per_profile` in the storage contract, called from both database test files.
  - `test_pipeline_does_not_send_duplicate`: Himalayas and WWR fakes return the same company and title; one job is in the email.
- [ ] **Step 2:** `uv run pytest` — new tests FAIL.
- [ ] **Step 3:** Implement. In `run_pipeline`, apply the filter to `scored` just before `select_jobs`.
- [ ] **Step 4:** `uv run pytest` — PASS. Postgres variant runs in CI.

### Task 5: Docs and checks

**Files:** Modify `docs/SPEC.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md` if it lists source files, `CHANGELOG.md`.

- [ ] **Step 1:** SPEC: §4 says WWR jobs are linked to every profile; §4.5 gives the region mapping; §5.4 says that until milestone 4 the other-source copy is skipped rather than merged, with the rules above; the §9 example reads `via We Work Remotely`. Record the 2026-12-22 trial: 214 listings from 30 days across both feeds, 168 "Anywhere in the World".
- [ ] **Step 2:** PLAN: note WWR built ahead of Jobicy and RemoteOK, with the reason from the design doc. CHANGELOG: one line.
- [ ] **Step 3:** Run every command in Global Constraints — all pass.
- [ ] **Step 4:** Hand the user:
  ```bash
  git checkout -b feat/wwr-source
  git add docs src tests CHANGELOG.md
  git commit -m "feat: add We Work Remotely source"
  git push -u origin feat/wwr-source
  gh pr create --fill && gh pr checks --watch
  ```
  PR text says what to review: the region mapping and the duplicate rules.
