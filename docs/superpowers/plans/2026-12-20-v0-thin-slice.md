# v0 Thin Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Daily GitHub Actions run that fetches Himalayas jobs, filters and scores them per profile, and emails each enabled profile its top ten new matches, never repeating a job.

**Architecture:** Existing ports (`Source`, `Storage`, `Notifier`, `Renderer`) get their first adapters. A `pipeline` module runs the SPEC §3 steps once per enabled profile over a shared fetched-job pool. Evaluations and sent history are keyed by `(user_id, profile_id, job_id)`. Neon Postgres in production, SQLite locally.

**Tech Stack:** Python 3.12, httpx, pydantic v2, SQLAlchemy 2 + Alembic, psycopg 3, smtplib, pytest, ruff, mypy, GitHub Actions.

**Spec:** [docs/SPEC.md](../../SPEC.md), [docs/PLAN.md](../../PLAN.md) ("Thin slice (v0)"), [docs/ARCHITECTURE.md](../../ARCHITECTURE.md), [multi-profile design](../specs/2026-12-20-multi-profile-design.md). Where this plan and SPEC disagree, SPEC wins; propose the SPEC change first (AGENTS.md rule 2).

## Global Constraints

- Python 3.12, type hints everywhere, `uv run mypy src` clean, pydantic for config and models, httpx for HTTP.
- Free only: no paid dependency or service (AGENTS rule 7).
- No live API calls in tests; tests use sanitized recorded fixtures in `tests/fixtures/` (rule 4). The one manual trial call is done by the agent, never in a test, and its findings go in the commit notes and SPEC §4.1.
- Never commit `.env`, `profile.yaml`, database files, real job listings, or real addresses. Fixtures keep real job structure but replace company names, URLs and descriptions with neutral text.
- Never log content: logs carry counts, gate names with counts, HTTP status, durations. All logging goes through `redaction.setup_logging`. Commands that print job content (`dry-run`) exit with an error when `GITHUB_ACTIONS=true`.
- Ports stay clean: pipeline imports only the four `Protocol`s. No dialect-specific SQL; schema changes go through Alembic.
- All timestamps UTC; convert to the profile timezone only when rendering.
- Each task ends green: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`, `uv run pytest`. Before staging a commit also run `uv run pre-commit run --files <staged files>` (it only checks tracked or staged files).
- The user commits and pushes by hand. The agent stages, suggests the message, and never commits or pushes. Commit groups are listed at the end.
- Update SPEC, PLAN, ARCHITECTURE and CHANGELOG in the same commit as the behaviour they describe.

## Decisions (confirmed by the user on 2026-12-20)

1. **Schema change for profiles:** rewrite the initial migration `0599129d5d9b` in place (no database has ever run it), so `profile_id` is part of the primary keys of `job_evaluations` and `sent_history` from the first revision. Keep the same revision id. A developer's local SQLite file from before this change must be deleted.
2. **Per-profile `enabled` flag:** `enabled: true|false` on each profile in the YAML; `run` sends only enabled profiles; `dry-run` evaluates all unless `--profile <id>` is given. This is how the three profiles go live one by one.
3. **Subject line:** `[<name>] Job Digest — <n> jobs · <date in profile timezone>`; empty day: `[<name>] Job Digest — no matches today`.

## Review Focus

- Region handling: `["United States"]` is excluded, `["United States", "India"]` and an empty Himalayas list (worldwide) are kept, and a job with no parseable region is kept and shown as `–`.
- Matching: `Java` in a title excludes "Java Developer" but not "JavaScript Engineer"; `Go` matches only as written and near a backend term; "distributed team" does not match the skill "distributed systems".
- Repeats: a second run the same day sends nothing new; a failed SMTP send records nothing as sent, so the next run retries.
- Email safety: job titles and companies containing `<`, `&` or quotes are HTML-escaped; links use only `http(s)` URLs.
- Isolation: one profile erroring, or one source failing, never stops the other profiles' emails, and the run still exits non-zero so GitHub flags it.

---

### Task 1: Multi-profile configuration

- [x] Execute [docs/superpowers/plans/2026-12-20-multi-profile.md](2026-12-20-multi-profile.md) in full, with this amendment: each profile entry gains `enabled: bool = True` (decision 2), carried onto the merged `Profile`, and `validate-profile` warns when no profile is enabled.

**Produces:** `load_profiles() -> list[Profile]`; `Profile` has `id`, `name`, `enabled`, `user_id`, `profile_version`, `timezone`, `eligible_regions`, `role_tiers`, `skills`, `skills_saturation`, `exclude`, `primary_languages`, `scoring`, `min_fit`.

### Task 2: `profile_id` in storage

**Files:**
- Modify: `migrations/versions/0599129d5d9b_initial_schema.py` (rewritten in place, decision 1)
- Modify: `src/job_digest/storage/tables.py`, `storage/base.py`, `storage/sqlalchemy_store.py`, `tests/integration/test_sqlite.py`
- Test: `tests/integration/test_sqlite.py`

**Interfaces:**
- Produces (all `user_id`-keyed methods gain `profile_id: str` directly after `user_id`): `JobEvaluation.profile_id`, `SentRecord.profile_id`, `get_jobs_for_evaluation(user_id, profile_id, since, max_age_days)`, `get_evaluation(user_id, profile_id, job_id)`, `has_been_sent(user_id, profile_id, job_id)`. New method `sent_job_ids(user_id: str, profile_id: str) -> set[int]` for bulk gate checks.

- [x] **Step 1: Write failing tests**: `test_same_job_can_be_sent_to_two_profiles` (same job, profiles `a` and `b`: both `add_sent` succeed, `has_been_sent` true for each, false for a third), `test_evaluations_are_separate_per_profile`, `test_sent_job_ids_per_profile`, `test_migration_creates_profile_keyed_tables` (upgrade head on an empty SQLite file; both tables have `profile_id` and a three-column primary key).
- [x] **Step 2: Run** `uv run pytest tests/integration/test_sqlite.py -v`. Expected: FAIL.
- [x] **Step 3: Implement** the edited initial migration (primary keys become `(user_id, profile_id, job_id)`; no batch mode needed), the table columns (`String(64)`), the pydantic models and store methods.
- [x] **Step 4: Run** `uv run pytest -q`. Expected: PASS.

### Task 3: Postgres support and CI

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`, `src/job_digest/storage/connection.py` (only if URL handling needs it)
- Create: `tests/integration/test_postgres.py`

**Interfaces:**
- Consumes: `SQLAlchemyStore` from Task 2.

- [x] **Step 1: Add dependency** `psycopg[binary]>=3` to `dependencies` in `pyproject.toml`; run `uv lock`.
- [x] **Step 2: Write `tests/integration/test_postgres.py`**: reuse the SQLite test bodies via a shared fixture parametrized by `DATABASE_URL`; skip when `JOB_DIGEST_TEST_POSTGRES_URL` is unset. Assert `upgrade head`, upsert, evaluation and sent-history round trips.
- [x] **Step 3: CI**: add a `postgres:16` service container to the `checks` job in `ci.yml` (pin the image by digest, matching how actions are pinned) and set `JOB_DIGEST_TEST_POSTGRES_URL=postgresql+psycopg://...` for the pytest step.
- [x] **Step 4: Verify** locally with a throwaway container if Docker exists, otherwise note that CI is the check. Run `uv run pytest -q`. Expected: PASS (Postgres test skipped locally without the URL). Docker was not available locally; Postgres tests skipped. CI is the check.

### Task 4: HTTP client, normalization and the Himalayas adapter

**Files:**
- Create: `src/job_digest/sources/http.py`, `src/job_digest/sources/himalayas.py`, `src/job_digest/processing/normalize.py`
- Modify: `src/job_digest/sources/__init__.py` (register)
- Test: `tests/unit/sources/test_http.py`, `tests/unit/sources/test_himalayas.py`, `tests/unit/processing/test_normalize.py`
- Create fixtures: `tests/fixtures/himalayas/page_full.json`, `page_partial.json`, `page_empty.json`

**Trial facts (agent call on 2026-12-20, `GET https://himalayas.app/jobs/api/search?q=backend%20engineer&sort=recent&page=1`):** top-level keys `comments, updatedAt, offset, limit (20), totalCount, jobs`. Job keys: `applicationLink, categories, companyLogo, companyName, companySlug, currency, description, employmentType ("Full Time"), excerpt, expiryDate (unix s), guid, locationRestrictions (list of country names), maxSalary, minSalary, parentCategories, pubDate (unix s), salaryPeriod ("annual"), seniority (list), timezoneRestrictions (list of numbers), title`. `totalCount` was 5000 for a two-word query, which suggests loose (OR-like) matching: verify in Step 1. Whether `guid` is unique per job (it began with the company page URL) and which other `salaryPeriod` values exist are verified in Step 1.

**Interfaces:**
- Produces:
  - `HttpClient(user_agent: str, delay_seconds: float = 1.0, max_retries: int = 4, transport: httpx.BaseTransport | None = None)` with `get_json(url: str, params: dict[str, str | int]) -> Any`; sleeps `delay_seconds` between calls; exponential backoff on 429 and 5xx; raises `SourceError` after the retries.
  - `normalize_title(title: str) -> str`, `normalize_company(name: str) -> str`, `infer_seniority(title: str) -> str | None` (SPEC §5.2–5.3).
  - `HimalayasSource(client: HttpClient, is_known: Callable[[str], bool], now: Callable[[], datetime])` implementing `Source`: `name = "himalayas"`, `complete_feed = False`, `fetch(queries, max_pages) -> Iterable[Job]`. Stops paging a query when any job on the page is already known, when the page is empty, or at `max_pages`. `SourceError` from one query is recorded and the next query still runs; raising happens only through `fetch_with_stats` below.
  - `fetch_with_stats(...) -> tuple[list[Job], SourceStats]` where `SourceStats(requests: int, jobs: int, failed_queries: int, http_statuses: dict[str, int])`.

- [x] **Step 1: Manual trial (agent, once, not in tests).** With the project User-Agent, fetch: `q=backend engineer`, `q=python`, `q=tech lead` (page 1, 2) and note: AND vs OR behaviour of a two-word `q`, uniqueness and shape of `guid`, all `salaryPeriod` and `employmentType` values seen, whether `country=<profile country>` narrows results, behaviour past the last page. Write the findings into SPEC §4.1 and the commit description. Use them to adjust Settings default queries if needed (default stays `backend engineer`, `tech lead`, `python`). Trial used a 2-second pause between requests.
- [x] **Step 2: Create sanitized fixtures** from the trial responses (neutral company names, `https://example.test/...` URLs, short fake descriptions; keep field types and a worldwide job with empty `locationRestrictions`, a restricted job, a job with pay, a job without).
- [x] **Step 3: Write failing tests**: `test_backoff_on_429_then_success`, `test_gives_up_after_max_retries_raises_source_error`, `test_user_agent_header_sent` (via `httpx.MockTransport`); `test_normalize_title_expands_sr_and_strips_remote_suffix` (`"Sr. Backend Eng. (Remote) – India"` → `"senior backend engineer"`), `test_normalize_company_strips_punctuation_and_case`, `test_infer_seniority_from_title_keywords`; adapter tests: `test_maps_fields_to_job` (pay period `annual`→`year`, `pubDate`→UTC `posted_at`, `categories`→`tags`, empty `locationRestrictions`→`["Worldwide"]`), `test_stops_paging_when_page_has_known_job`, `test_respects_max_pages`, `test_failed_query_does_not_stop_others`, `test_empty_page_stops`.
- [x] **Step 4: Run** `uv run pytest tests/unit/sources tests/unit/processing -v`. Expected: FAIL.
- [x] **Step 5: Implement** as per Interfaces. `source_job_id` and `source_url` come from `guid` unless Step 1 shows `guid` is not per-job, in which case use the job path from `applicationLink`; record the decision in SPEC §4. Register `himalayas` with `register_source(name, adapter, required_env=set())`.
- [x] **Step 6: Run** `uv run pytest -q`. Expected: PASS.

### Task 5: Region resolution and gates

**Files:**
- Create: `src/job_digest/processing/regions.py`, `src/job_digest/processing/gates.py`
- Test: `tests/unit/processing/test_regions.py`, `tests/unit/processing/test_gates.py`

**Interfaces:**
- Consumes: `Job`, `Profile`.
- Produces:
  - `resolve_regions(job: Job) -> tuple[list[str], Literal["structured", "description", "none"]]`: structured regions win; otherwise a keyword pass over the description (patterns such as "US only", "EU only", "must reside in", "UK only", "Canada only"); otherwise `([], "none")`.
  - `is_region_eligible(regions: list[str], eligible: list[str]) -> bool`: true when `regions` is empty (unknown) or any region equals an eligible entry or a worldwide alias (`worldwide`, `anywhere`, `global`, `remote`), compared case-insensitively on whole entries.
  - `evaluate_gates(job: Job, profile: Profile, now: datetime, max_age_days: int, sent_ids: set[int]) -> str | None`: returns the first failing gate name (`region`, `excluded_role`, `excluded_level`, `excluded_language`, `too_old`, `already_sent`) or `None`. Title matching is case-insensitive and on whole words; multi-word entries match as phrases. All Himalayas jobs are remote, so there is no remote gate in v0.

- [x] **Step 1: Write failing tests**: `test_structured_regions_used_first`, `test_empty_structured_list_means_worldwide`, `test_description_keyword_us_only`, `test_unparseable_regions_kept_as_unknown`, `test_us_only_not_eligible_for_india_profile`, `test_us_and_india_eligible`, `test_java_excludes_java_developer_not_javascript`, `test_head_of_level_excluded`, `test_too_old_after_max_age_days`, `test_already_sent_excluded_with_reason`, `test_gate_order_reports_first_failure`.
- [x] **Step 2: Run** `uv run pytest tests/unit/processing -v`. Expected: FAIL.
- [x] **Step 3: Implement** the three functions with compiled word-boundary regexes (`re.escape`, `\b` edges; for entries with non-word edges such as `C#`, use lookarounds).
- [x] **Step 4: Run** `uv run pytest tests/unit/processing -v`. Expected: PASS.

### Task 6: Scoring and selection

**Files:**
- Create: `src/job_digest/processing/scoring.py`, `src/job_digest/processing/selection.py`
- Create fixtures: `tests/fixtures/skills/false_positives.yaml`, `true_positives.yaml`
- Test: `tests/unit/processing/test_scoring.py`, `test_selection.py`, `test_skill_fixtures.py`

**Interfaces:**
- Produces:
  - `score_job(job: Job, profile: Profile) -> ScoreResult` with `ScoreResult(role_points: int, matched_tier: int | None, skills: list[SkillMatch], fit: int, score: int, breakdown: dict[str, Any])`; `SkillMatch(name: str, location: Literal["title_tags","description","nice_to_have"], factor: float)`. In v0 `score == fit` (completeness and language penalty are deferred and recorded as `0` in the breakdown).
  - Role fit: points of the highest tier with a whole-word title match against `title_normalized`; else 0 (SPEC §7.1).
  - Skills fit: `40 × min(1, Σ weight × factor / skills_saturation)`; factor 1.0 title/tags, 0.5 description, 0.25 inside "nice to have", "bonus" or "preferred" text; each skill once (SPEC §7.2–7.3). Honour `aliases`, `case_sensitive`, `require_near`, `scope`.
  - `select_jobs(candidates: list[tuple[Job, ScoreResult]], profile: Profile, now: datetime, recent_days: int, top_n: int) -> tuple[list[tuple[Job, ScoreResult]], bool]` returning the selected jobs and `thin_day`. Drops `fit < min_fit`; recent bucket first, older jobs only if the recent bucket is below `top_n`; sorted by `score` then newer `posted_at`.

- [x] **Step 1: Write failing tests** with the spec's values: `test_role_tier_highest_match_wins`, `test_title_with_no_tier_gets_zero_role_points`, `test_skill_location_factors` (title 1.0, description 0.5, nice-to-have 0.25), `test_skill_counts_once`, `test_saturation_caps_skills_fit_at_40`, `test_skills_alone_cannot_reach_min_fit` (role 0, full skills = 40 < 45), `test_go_needs_case_and_backend_context`, `test_vendor_alias_scope_title_tags`, `test_select_prefers_recent_bucket`, `test_select_adds_older_only_when_short`, `test_select_ties_broken_by_newer`, `test_select_thin_day_flag`. `test_skill_fixtures.py` loads both YAML files and asserts every false-positive sentence matches no skill and every true positive matches (seed with "remote-first distributed team", "go-to-market", "customer support agents" as false positives).
- [x] **Step 2: Run** `uv run pytest tests/unit/processing -v`. Expected: FAIL.
- [x] **Step 3: Implement** with a compiled-pattern cache per profile. Title-tier matching reuses the whole-word helper from Task 5 (move it to `processing/text.py` if both import it).
- [x] **Step 4: Run** `uv run pytest -q`. Expected: PASS.

### Task 7: Renderer and SMTP notifier

**Files:**
- Create: `src/job_digest/renderers/compact.py`, `src/job_digest/notifiers/smtp.py`
- Modify: `src/job_digest/renderers/base.py`, `renderers/__init__.py`, `notifiers/base.py`, `notifiers/__init__.py`, `.env.example` (no change expected; verify)
- Test: `tests/unit/renderers/test_compact.py`, `tests/unit/notifiers/test_smtp.py`

**Interfaces:**
- Changes the protocols: `Renderer.render(profile_name: str, jobs: list[tuple[Job, JobEvaluation]], thin_day: bool, source_failures: list[str], timezone: str, now: datetime) -> RenderedEmail`; `RenderedEmail(subject: str, text: str, html: str)`; `Notifier.send(to: str, email: RenderedEmail) -> None`. Update the existing registries and tests that referenced the old signatures.
- `CompactRenderer` registered as `compact`, `SmtpNotifier` as `smtp` with `required_env={"SMTP_HOST","SMTP_PORT","SMTP_USERNAME","SMTP_PASSWORD","NOTIFY_TO"}`.
- `SmtpNotifier.send` uses `smtplib.SMTP(host, port)`, `starttls()`, `login`, and a `multipart/alternative` message (plain text first, then HTML); `From` is `SMTP_USERNAME`.

- [x] **Step 1: Write failing tests**: `test_subject_with_jobs` (`[Backend Lead] Job Digest — 3 jobs · 20 Dec`), `test_subject_empty_day`, `test_job_lines_follow_spec_layout` (title linked to `apply_url`, `— company · score`, second line with type · seniority · regions or `–` · pay with period · `3d ago` · `via Himalayas`, third line matched skills), `test_thin_day_note_present_only_when_thin`, `test_source_failure_footer`, `test_html_escapes_title_and_company`, `test_non_http_apply_url_rendered_as_plain_text`, `test_age_label_uses_utc_days`; notifier tests with a fake `smtplib.SMTP` object: `test_sends_multipart_with_starttls_and_login`, `test_smtp_error_propagates`.
- [x] **Step 2: Run** `uv run pytest tests/unit/renderers tests/unit/notifiers -v`. Expected: FAIL.
- [x] **Step 3: Implement** both. Date/time shown in the profile timezone via `zoneinfo`.
- [x] **Step 4: Run** `uv run pytest -q`. Expected: PASS.

### Task 8: Pipeline and CLI

**Files:**
- Create: `src/job_digest/pipeline.py`
- Modify: `src/job_digest/cli.py`, `src/job_digest/config/settings.py` (only if a new setting is needed)
- Test: `tests/unit/test_pipeline.py`, `tests/unit/test_cli.py`, `tests/unit/test_pipeline_logs.py`

**Interfaces:**
- Consumes: Tasks 1–7.
- Produces:
  - `run_pipeline(settings: Settings, profiles: list[Profile], storage: Storage, sources: list[Source], renderer: Renderer, notifier: Notifier | None, now: datetime, notify_to: str) -> RunSummary`; `notifier=None` means dry run. `RunSummary(outcome: Literal["ok","partial","failed"], per_profile: dict[str, ProfileResult], source_stats: dict[str, SourceStats], funnel: dict[str, int])`; `ProfileResult(selected: int, sent: bool, error: str | None, preview: RenderedEmail | None)`.
  - Order per SPEC §3: fetch from enabled sources → `upsert_jobs` → for each profile: load candidates (`get_jobs_for_evaluation`), gates (store `excluded` evaluations with reason), score, store `eligible_not_sent`, `select_jobs`, render, send, then in one step record `sent` evaluations and `add_sent` — only after a successful send.
  - Each profile runs in its own try/except; an error is recorded in its `ProfileResult` and the others continue. Outcome is `failed` if every source failed or any send failed, `partial` if any source or profile failed, else `ok`. The funnel records counts only: fetched, new, per-gate excluded, scored, below `min_fit`, selected, sent.
  - CLI: `job-digest run` (enabled profiles, real notifier, exit code 1 unless outcome `ok`), `job-digest dry-run [--profile ID ...]` (all profiles unless named, no notifier, prints each rendered text email to stdout, exits 2 when `GITHUB_ACTIONS=true`), `job-digest validate-profile`. `run` calls `ensure_required_env_vars(collect_required_env(...))` first, migrates the database, then runs.

- [x] **Step 1: Write failing tests** with in-memory SQLite, a fake source returning fixture jobs, a fake notifier and a fixed `now`: `test_second_run_sends_no_repeats`, `test_failed_send_marks_nothing_sent`, `test_profiles_have_independent_sent_history`, `test_one_profile_error_does_not_stop_others`, `test_all_sources_failed_gives_failed_outcome`, `test_source_failure_footer_passed_to_renderer`, `test_empty_day_still_sends_no_matches_email`, `test_only_enabled_profiles_sent_by_run`, `test_dry_run_sends_nothing_and_returns_previews`; `test_dry_run_refuses_in_github_actions`, `test_run_stops_naming_missing_env_vars`; `test_logs_contain_no_job_or_profile_content` (capture logs through `setup_logging`, assert no title, company, skill name or address appears).
- [x] **Step 2: Run** `uv run pytest tests/unit -v`. Expected: FAIL.
- [x] **Step 3: Implement** `run_pipeline` and the CLI wiring; build the source with `is_known=lambda sid: storage.get_job("himalayas", sid) is not None`. Migrate with Alembic (`schema.ensure_schema`) on start. Add one structured log line per step with counts.
- [x] **Step 4: Run** `uv run pytest -q`. Expected: PASS.

### Task 9: Workflow, deployment and first live run

**Files:**
- Create: `.github/workflows/digest.yml`
- Test: `tests/unit/test_workflow_env.py`
- Modify: `README.md`, `docs/HOWTO.md`, `docs/PLAN.md`, `CHANGELOG.md`

- [x] **Step 1: Write failing test** `test_every_env_example_variable_is_wired_in_digest_workflow`: every non-commented variable in `.env.example` (except `DATABASE_URL`'s local default being overridden) appears in the `env:` block of `digest.yml`, and `JOB_DIGEST_PROFILE` is present.
- [x] **Step 2: Write `digest.yml`**: triggers `schedule: cron "15 2 * * *"` and `workflow_dispatch`; `permissions: contents: read`; actions pinned by commit SHA as in `ci.yml`; `persist-credentials: false`; steps: checkout, install deps, `job-digest validate-profile`, `job-digest run`; `env` from secrets (`DATABASE_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `NOTIFY_TO`, `ALERT_TO`, `JOB_DIGEST_PROFILE`). Verify with `zizmor` if installed. `zizmor` was not installed locally.
- [x] **Step 3: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 4: Guide the user through setup (manual, user acts):** create a Neon project and copy its connection string with the scheme changed to `postgresql+psycopg://`; create a Gmail app password (2-Step Verification required); add the secrets in the repository's **Settings → Secrets and variables → Actions**; paste the contents of local `profile.yaml` into `JOB_DIGEST_PROFILE` with only the profiles to go live set `enabled: true`; run the **digest** workflow by hand. Expected: one email per enabled profile, and a log showing counts only.
- [ ] **Step 5: Confirm the next day's scheduled run** sends no repeated jobs and no job content or addresses appear in the public logs.

### Task 10: Dry-run calibration and going live profile by profile

Manual, with the user; code changes only for fixtures.

- [ ] **Step 1: Run** `uv run job-digest dry-run` locally against a local SQLite database for all three profiles (needs `.env` and `profile.yaml`; run it on a few days of fetched data if possible).
- [ ] **Step 2: Review each profile's top ten together.** Adjust `min_fit` (raise to 50 when noisy, 42–43 when thin, never 40 or below) and `skills_saturation` in the local `profile.yaml`; bump that profile's `profile_version`.
- [ ] **Step 3: Add every skill false positive found** to `tests/fixtures/skills/false_positives.yaml` before changing a rule.
- [ ] **Step 4: Go live one profile at a time**: set `enabled: true` for the best-tuned profile, update the `JOB_DIGEST_PROFILE` secret, run the workflow, check the email; repeat for the next profile.
- [ ] **Step 5: Record outcomes** in PLAN (what shipped, what moved to the roadmap) and CHANGELOG.

---

## Commit groups (user commits; at most six)

| # | Tasks | Message |
|---|---|---|
| 1 | 1 | `feat: multiple profiles per user in one profile file` |
| 2 | 2, 3 | `feat: profile-keyed storage and postgres support` |
| 3 | 4 | `feat: himalayas source with http client and normalization` |
| 4 | 5, 6 | `feat: region parsing, gates, scoring and selection` |
| 5 | 7, 8 | `feat: email renderer, smtp notifier, pipeline and cli` |
| 6 | 9 | `feat: daily digest workflow and deployment docs` |

## Self-review notes

- **Spec coverage (v0 subset):** SPEC §3 steps 1–2, 3–4 (fetch, normalize), 7–11 (gates, score, select, send, record) are covered; step 5 dedupe, step 6 closed jobs and step 12 alerts are deferred as in PLAN. §6 gates, §7.1–7.3 scoring, §8 selection, §9.2 layout, §10 storage and §12 commands are covered; §7.4 completeness, §7.5 language penalty, §10.3 retention and §11 alerts are deferred.
- **Known risk:** the Himalayas trial (Task 4, Step 1) may show that queries are loose, and then job volume and noise are higher than expected; gates and `min_fit` are the control, and Task 10 is where it shows.
- **Not in this plan:** other sources, keepalive (GitHub disables schedules after 60 days without repository activity; add before that), Outlook, WhatsApp, the duplicate-across-profiles flag.
