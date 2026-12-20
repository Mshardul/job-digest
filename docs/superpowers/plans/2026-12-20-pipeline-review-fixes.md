# Pipeline review fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the fetch-to-email review findings: Actions privacy, skip-rescore emails, candidate links, repeat sends, fetch health, resume, and the agreed smaller gaps.

**Architecture:** Patch the current CLI, pipeline, storage, Himalayas adapter, gates, scoring, renderer and Makefile in place. Fetch stays the only writer of new `profile_job_matches` rows. Non-fetch commands do not rewrite fetch health. Spec, security notes and plan docs change in the same work.

**Tech Stack:** Python 3.12, pydantic, SQLAlchemy, Alembic, httpx, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-12-20-pipeline-review-fixes-design.md`

## Global Constraints

- SPEC.md wins if code and spec disagree; update SPEC in the task that changes the behaviour.
- Do not open, print, grep, summarize, or quote `.env`, `profile.yaml`, `*.db`, `*.sqlite`, or GitHub secret values.
- No live Himalayas or SMTP calls in tests.
- Logs carry counts only. Commands that print job content still refuse to run in GitHub Actions.
- Database code stays portable. No dialect-specific SQL.
- Do not commit unless the user asks.
- Python 3.12, type hints, mypy clean.
- Before finishing: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`, `uv run pytest`, `uv run pre-commit run --all-files`.

## Review Focus

- A migrate or connect failure whose exception text contains `DATABASE_URL` must not appear in Actions logs or stderr; the process exits 1 and logs only the exception class.
- `validate-profile` in Actions with a low `min_fit` must not print a profile id; locally it may still name the profile.
- A second `preview` of an unchanged eligible job must still print that job’s matched skills.
- `preview` after a fallback evaluation of unlinked jobs must not create `profile_job_matches` rows, and a later fetch must still be what links search hits.
- SMTP success followed by a crash before history is written must not resend once evaluation status is `sent` or a history row exists; a true SMTP failure must still retry.

## File map

- `src/job_digest/cli.py` — privacy wrappers, `--profile` validation, resume from last fetch, footer from last fetch, HTTP client close, missing subcommand.
- `src/job_digest/config/profile.py` — timezone validation; Actions-safe validate output stays in CLI.
- `src/job_digest/storage/schema.py`, `migrations/env.py` — repo-root Alembic config; migrate logs on app handlers.
- `src/job_digest/pipeline.py` — skip-rescore skills, read-only fallback fingerprints, batch evaluation reads, sent-status, failed queries, run summary, query-list reuse, known-id reuse, region cache.
- `src/job_digest/storage/base.py`, `sqlalchemy_store.py` — batch match/evaluation reads, update-only mark, batch idempotent sent history, pair-safe job lookup, drop unused `max_age_days`.
- `src/job_digest/sources/himalayas.py` — skip blank guid and bad pubDate.
- `src/job_digest/processing/regions.py`, `scoring.py` — worldwide eligibility; nice-to-have span.
- `src/job_digest/renderers/compact.py` — display source names in the footer.
- `src/job_digest/notifiers/smtp.py` — 30s timeout.
- `Makefile` — `make run` continues to send after partial fetch; quote `PROFILE`.
- `pyproject.toml` — runtime `pyyaml`.
- `docs/SPEC.md`, `docs/SECURITY.md`, `docs/PLAN.md`, `CHANGELOG.md` — agreed behaviour.
- Tests under `tests/unit/` and `tests/integration/` as named in each task.

---

### Task 1: Actions privacy and migrate safety

**Files:**
- Modify: `src/job_digest/cli.py`
- Modify: `src/job_digest/storage/schema.py`
- Modify: `migrations/env.py`
- Modify: `docs/SECURITY.md`
- Modify: `docs/SPEC.md` (§2.5 / §12 validate output)
- Test: `tests/unit/test_cli_run.py`
- Test: `tests/unit/test_cli_validate_profile.py`

**Interfaces:**
- Consumes: existing `ensure_schema()`, `SQLAlchemyStore`, `validate_profile()`, `setup_logging()`
- Produces: `_run_command` catches migrate/store-open failures; `_cmd_validate_profile` hides profile detail when `GITHUB_ACTIONS=true`; `ensure_schema` loads Alembic config from the repository root

- [ ] **Step 1: Write the failing tests**

In `tests/unit/test_cli_run.py`:

```python
def test_migrate_failure_hides_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:secret@host/db")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", "unused")
    monkeypatch.setattr(
        "job_digest.cli.ensure_schema",
        lambda: (_ for _ in ()).throw(
            RuntimeError("could not connect postgresql+psycopg://user:secret@host/db")
        ),
    )
    # load_profiles must succeed with a minimal valid profile in JOB_DIGEST_PROFILE
    code = main(["fetch"])
    captured = capsys.readouterr()
    assert code == 1
    assert "secret" not in captured.out + captured.err
    assert "postgresql+psycopg://user:secret@host/db" not in captured.out + captured.err
```

Use the same minimal profile YAML helper as `tests/unit/test_pipeline.py`. Also set the other env vars `fetch` requires (`DATABASE_URL` is enough besides the profile). If `fetch` needs more, set placeholders that are not secrets.

In `tests/unit/test_cli_validate_profile.py`:

```python
def test_validate_profile_hides_ids_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    # profile with min_fit at or below skills_fit so a warning would name the id
    code = main(["validate-profile"])
    captured = capsys.readouterr()
    assert "backend-lead" not in captured.out + captured.err
```

Keep or add a local test that the same warning still includes the profile id when `GITHUB_ACTIONS` is unset.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/test_cli_run.py::test_migrate_failure_hides_database_url tests/unit/test_cli_validate_profile.py::test_validate_profile_hides_ids_in_github_actions -v`

Expected: FAIL because migrate errors still traceback and validate still prints the id.

- [ ] **Step 3: Implement the privacy wrappers**

In `_run_command`, wrap `ensure_schema()` and `SQLAlchemyStore(...)` in `try/except Exception`. On failure, `logger.error("pipeline failed: %s", exc.__class__.__name__)` and return 1. Do not log `str(exc)`.

In `_cmd_validate_profile`, if `os.getenv("GITHUB_ACTIONS") == "true"`: print `Profile is valid.` or `Profile is invalid.` plus `N warnings` / `N errors` with no profile ids, field values, or YAML snippets. Locally keep the current per-line output.

In `ensure_schema`, resolve `alembic.ini` from `Path(__file__).resolve().parents[3]` (repo root from `src/job_digest/storage/schema.py`). Stop Alembic `fileConfig` from replacing application handlers: in `migrations/env.py`, skip `fileConfig` when the root logger already has handlers, or pass a config that does not install a second stderr handler. After migrate, CLI already calls `setup_logging` again.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/test_cli_run.py tests/unit/test_cli_validate_profile.py tests/unit/test_pipeline_logs.py -v`

Expected: PASS

- [ ] **Step 5: Update SPEC §12 and SECURITY.md §2.4** so Actions `validate-profile` output is counts and generic messages only, and migrate/connect failures log the exception class only.

---

### Task 2: Skip-rescore skills, read-only fallback links, batched evaluation reads

**Files:**
- Modify: `src/job_digest/pipeline.py`
- Modify: `src/job_digest/storage/base.py`
- Modify: `src/job_digest/storage/sqlalchemy_store.py`
- Modify: `docs/SPEC.md` (§4.0, §10.1)
- Test: `tests/unit/test_pipeline.py`
- Test: `tests/integration/storage_contract.py`
- Test: `tests/integration/test_sqlite.py`
- Test: `tests/integration/test_postgres.py`

**Interfaces:**
- Consumes: `job_fingerprint`, `link_profile_jobs`, `upsert_evaluations`
- Produces:
  - `Storage.profile_job_matches(user_id, profile_id, job_ids) -> dict[int, tuple[int | None, str | None]]`
  - `Storage.get_evaluations(user_id, profile_id, job_ids) -> dict[int, JobEvaluation]`
  - `Storage.mark_profile_jobs_evaluated(...)` batch update-only; single-row `mark_profile_job_evaluated` may remain as a wrapper
  - `_score_from_evaluation` copies `matched_skills` into `ScoreResult.skills`

- [ ] **Step 1: Write the failing tests**

In `tests/unit/test_pipeline.py`:

```python
def test_second_preview_keeps_matched_skills(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch, notifier=None)
    summary, _ = _run(store, monkeypatch, notifier=None)
    preview = summary.per_profile["backend-lead"].preview
    assert preview is not None
    assert "Python" in preview.text


def test_fallback_evaluation_does_not_create_profile_links(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.upsert_jobs([_job()])
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [],
        CompactRenderer(),
        None,
        NOW,
        "digest@example.test",
        fetch=False,
    )
    job = store.get_job("himalayas", "job-1")
    assert job is not None and job.id is not None
    version, fingerprint = store.profile_job_match("me", "backend-lead", job.id)
    assert version is None and fingerprint is None
```

`_run` currently always passes a notifier. Add a `notifier` argument that can be `None` for preview-style runs, or call `run_pipeline` directly with `notifier=None` and `fetch=True` then a second call with `fetch=False`.

In `tests/integration/storage_contract.py`, add `assert_mark_evaluated_does_not_insert_match` and `assert_batch_match_and_evaluation_reads`. Wire them from sqlite and postgres tests.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/test_pipeline.py::test_second_preview_keeps_matched_skills tests/unit/test_pipeline.py::test_fallback_evaluation_does_not_create_profile_links -v`

Expected: FAIL. Second preview text lacks `Python`, and fallback evaluation inserts a match row.

- [ ] **Step 3: Implement reuse, update-only marks, and batch reads**

`_score_from_evaluation` rebuilds `ScoreResult.skills` from `evaluation.matched_skills` (`name`, `location`, `factor`).

At the start of each profile evaluation, load candidates, then `profile_job_matches` and `get_evaluations` for those ids. Reuse when version and fingerprint match. Do not call per-job `profile_job_match` / `get_evaluation`.

`mark_profile_job_evaluated`: if no match row exists, return without inserting. After the candidate loop, batch-update fingerprints for jobs that were scored or excluded and already had a match row.

Keep writing `job_evaluations` for fallback jobs.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/test_pipeline.py tests/integration/test_sqlite.py tests/integration/test_postgres.py -v`

Expected: PASS. Postgres may skip if no service container; sqlite must pass.

- [ ] **Step 5: Update SPEC §4.0 and §10.1** — fallback evaluation does not write search links; skip-rescore reuses stored matched skills; evaluation match updates are batched.

---

### Task 3: Repeat prevention after a successful send

**Files:**
- Modify: `src/job_digest/pipeline.py`
- Modify: `src/job_digest/storage/base.py`
- Modify: `src/job_digest/storage/sqlalchemy_store.py`
- Modify: `src/job_digest/processing/gates.py` only if sent checks move there
- Modify: `docs/SPEC.md` (§3.8, §8)
- Test: `tests/unit/test_pipeline.py`
- Test: `tests/integration/storage_contract.py`

**Interfaces:**
- Consumes: `RunRecord.id` from `start_run`
- Produces: `Storage.add_sent_many(records: Iterable[SentRecord]) -> None` idempotent on `(user_id, profile_id, job_id)`; pipeline writes history before marking evaluations `sent`; already-sent if id in `sent_ids` or stored evaluation status is `sent`

- [ ] **Step 1: Write the failing tests**

```python
def test_sent_evaluation_without_history_is_not_resent(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)
    job = store.get_job("himalayas", "job-1")
    assert job is not None and job.id is not None
    # delete or never write history: simulate by inserting evaluation status sent
    # after clearing sent_history if the store can; otherwise write evaluation
    # status sent and ensure sent_job_ids is empty via a test double.
```

Practical approach: after a successful `_run`, the job is in history. Add a store method test that `add_sent_many` twice does not raise. Add a pipeline test with a storage wrapper whose `sent_job_ids` returns empty while `get_evaluations` returns status `sent`; the next run must select 0 jobs.

```python
def test_add_sent_many_is_idempotent(...):
    store.add_sent_many([record])
    store.add_sent_many([record])
    assert store.has_been_sent(...)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/test_pipeline.py::test_sent_evaluation_without_history_is_not_resent tests/integration/test_sqlite.py -k sent -v`

Expected: FAIL until status `sent` is honoured and batch insert exists.

- [ ] **Step 3: Implement option A**

After `notifier.send` returns, call `add_sent_many` with `run_id=run.id`, then `upsert_evaluations` with status `sent`. `add_sent_many` loads existing keys and inserts only missing rows.

When building `sent_ids`, union history ids with candidate jobs whose stored evaluation status is `sent`. Reuse and gates both see that set.

Keep `add_sent` as a one-record wrapper if tests still use it.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/test_pipeline.py tests/integration/test_sqlite.py -v`

Expected: PASS. Existing `test_failed_send_marks_nothing_sent` still passes.

- [ ] **Step 5: Update SPEC §3.8 and §8** — history is written immediately after a successful send; evaluation status `sent` also blocks a repeat.

---

### Task 4: Failed queries, resume, make run, and footer on later send

**Files:**
- Modify: `src/job_digest/pipeline.py`
- Modify: `src/job_digest/cli.py`
- Modify: `src/job_digest/renderers/compact.py`
- Modify: `Makefile`
- Modify: `docs/SPEC.md` (§4.2, §9.2, §12)
- Test: `tests/unit/test_pipeline.py`
- Test: `tests/unit/test_cli.py` or `tests/unit/test_cli_run.py`
- Test: `tests/unit/sources/test_himalayas.py` (already covers failed_queries)

**Interfaces:**
- Consumes: `SourceStats.failed_queries`, `get_recent_runs`
- Produces: funnel keys `did_fetch` (`1` only when this run fetched) and `fetch_complete`; `_previous_fetch_incomplete` uses the latest run with `did_fetch=1`; `preview`/`send` pass display source names from that run’s `source_stats` when `failed_queries > 0` or the source is listed failed

- [ ] **Step 1: Write the failing tests**

```python
def test_failed_query_marks_run_partial_and_sets_footer(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeSource([_job()])
    source.fetch_with_stats = ...  # return jobs plus SourceStats(failed_queries=1)
    summary, notifier = _run(store, monkeypatch, sources=[source])
    assert summary.outcome == "partial"
    assert summary.funnel["fetch_complete"] == 0
    assert any("Himalayas was unavailable today." in email.text for _, email in notifier.sent)


def test_preview_does_not_clear_incomplete_fetch(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # first run: fetch with failed_queries=1
    # second run: fetch=False preview
    # CLI resume helper or a small unit test of _previous_fetch_incomplete
    # after both runs, resume is still true
```

Put `_previous_fetch_incomplete` under test with a real sqlite store: finish a fetch run with `did_fetch=1` and `fetch_complete=0`, then finish a preview run with `did_fetch=0` and `fetch_complete=1`, and assert resume is still true.

Add a pipeline test that `fetch=False` after a failed fetch still renders `Himalayas was unavailable today.`

Makefile: a unit test is optional; document the recipe change. If there is no make test harness, verify the recipe by reading it after the edit.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/test_pipeline.py::test_failed_query_marks_run_partial_and_sets_footer tests/unit/test_pipeline.py::test_preview_does_not_clear_incomplete_fetch -v`

Expected: FAIL

- [ ] **Step 3: Implement fetch health, resume, footer, Makefile**

After each source, if `combined.failed_queries > 0`, append `source.name` to `source_failures` and count it toward incomplete fetch. Outcome is `partial` unless every source failed.

Funnel always includes `did_fetch` (`1` if `fetch` else `0`). Write `fetch_complete` only when `did_fetch=1`; non-fetch runs omit it or copy nothing that resume will read.

`_previous_fetch_incomplete` walks `get_recent_runs` until it finds `did_fetch=1` (look back a small limit such as 20). Resume if that run is `running` or `fetch_complete` is 0.

For `fetch=False`, load that same latest fetch run and, for each source whose stats show `failed_queries > 0`, append the adapter name to `source_failures`. Renderer maps `himalayas` to `Himalayas` in the footer.

`cli.py` `_build_sources` must receive the known-id set from the same resume decision.

Makefile `run`:

```make
run: validate
	-$(JOB_DIGEST) fetch --enabled
	$(JOB_DIGEST) send
	@test ! -f .job-digest-run-failed
```

Prefer an explicit shell recipe that saves fetch’s status, always runs send, then exits with fetch’s status if fetch failed, else send’s status. Do not use a stamp file in the repo.

Quote `--profile "$(PROFILE)"` on fetch and preview.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/test_pipeline.py tests/unit/test_cli.py tests/unit/renderers/test_compact.py -v`

Expected: PASS

- [ ] **Step 5: Update SPEC §4.2, §9.2 and §12** for incomplete fetch on failed queries, resume ignoring non-fetch runs, `make run` sending after partial fetch, and footer on later `preview`/`send`.

---

### Task 5: Regions, nice-to-have span, listing skips, profile checks, footer labels

**Files:**
- Modify: `src/job_digest/processing/regions.py`
- Modify: `src/job_digest/processing/scoring.py`
- Modify: `src/job_digest/sources/himalayas.py`
- Modify: `src/job_digest/config/profile.py`
- Modify: `src/job_digest/cli.py`
- Modify: `docs/SPEC.md` (§4.1 note, §6.2, §7.2)
- Test: `tests/unit/processing/test_regions.py`
- Test: `tests/unit/processing/test_scoring.py`
- Test: `tests/unit/sources/test_himalayas.py`
- Test: `tests/unit/config/test_profile.py`
- Test: `tests/unit/test_cli_run.py`

**Interfaces:**
- Consumes: `WORLDWIDE_ALIASES`, `NICE_TO_HAVE`, `map_job`
- Produces: `is_region_eligible` no longer unions worldwide aliases into every profile; `_locate_skill` uses the match span; `map_job` returns `None` or fetch skips invalid listings; profile timezone validator; CLI errors on unknown `--profile`

- [ ] **Step 1: Write the failing tests**

Change `test_empty_structured_list_means_worldwide` so Worldwide is eligible only when the profile lists a worldwide region:

```python
assert not is_region_eligible(["Worldwide"], ["India"])
assert is_region_eligible(["Worldwide"], ["India", "Worldwide"])
assert is_region_eligible([], ["India"])
```

Scoring: a description that mentions Python in the required section and “bonus” later must keep factor 0.5 for Python. A description where Python appears only after “nice to have” must use 0.25.

Himalayas: fixture job with `guid: ""` is omitted; fixture job with missing `pubDate` is omitted.

Profile: `timezone: Not/AZone` fails validation.

CLI: `main(["preview", "--profile", "does-not-exist"])` exits 1 and names the missing id on a local run. In Actions, do not print the id; print a generic unknown-profile error.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/processing/test_regions.py tests/unit/processing/test_scoring.py tests/unit/sources/test_himalayas.py tests/unit/config/test_profile.py -v`

Expected: FAIL on the new assertions

- [ ] **Step 3: Implement the gate, score, listing and CLI checks**

`is_region_eligible`: compare job regions to the profile list; treat a job region as worldwide only when that job region is a worldwide alias **and** the profile listed a worldwide alias. Empty job regions still pass.

Nice-to-have: find the earliest `NICE_TO_HAVE` match in the description; if the skill match start is at or after that index, factor 0.25, else 0.5. Title/tag matches stay 1.0.

`_fetch_query`: skip raw jobs with blank guid or non-numeric pubDate; do not call `map_job` for those. Count skips on `SourceStats` as `skipped_jobs` if that field is added; otherwise a log count is enough.

Profile model: `ZoneInfo(timezone)` in a validator.

CLI: after loading profiles, if `profile_ids` is set and any id is missing, exit 1.

Renderer footer: `SOURCE_LABELS.get(source, source)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/processing/test_regions.py tests/unit/processing/test_scoring.py tests/unit/sources/test_himalayas.py tests/unit/config/test_profile.py tests/unit/test_cli_run.py tests/unit/renderers/test_compact.py -v`

Expected: PASS

- [ ] **Step 5: Update SPEC §6.2, §7.2 and §4** — worldwide follows the profile list; unknown still kept; nice-to-have is span-based; blank guid and missing pubDate are skipped.

---

### Task 6: Run summary, SMTP timeout, packaging, storage lookup, cleanups

**Files:**
- Modify: `src/job_digest/pipeline.py`
- Modify: `src/job_digest/cli.py`
- Modify: `src/job_digest/notifiers/smtp.py`
- Modify: `src/job_digest/storage/sqlalchemy_store.py`
- Modify: `src/job_digest/storage/base.py`
- Modify: `src/job_digest/sources/http.py` only if close is already present
- Modify: `pyproject.toml`
- Modify: `Makefile`
- Modify: `docs/SPEC.md` (§10.5)
- Modify: `docs/PLAN.md`
- Modify: `CHANGELOG.md`
- Test: `tests/unit/notifiers/test_smtp.py`
- Test: `tests/unit/test_pipeline.py`
- Test: `tests/integration/storage_contract.py`
- Test: `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `SourceStats.http_statuses`, gate reasons, evaluation statuses
- Produces: `run.source_stats` includes `http_statuses` and `duration_seconds`; `run.funnel` includes `excluded_by_gate`; `run.status_counts` filled; `ended_at` is finish time; `SmtpNotifier` passes `timeout=30`; `get_jobs_for_evaluation(user_id, profile_id, since)`; `main([])` exits 2

- [ ] **Step 1: Write the failing tests**

SMTP fake factory records timeout if the real constructor signature is wrapped; at minimum assert `smtplib.SMTP` is constructed with timeout 30 by injecting a factory `(host, port, timeout=30)`.

Pipeline: after a run, `get_recent_runs(1)[0].ended_at` is timezone-aware and `status_counts` is non-empty when jobs were evaluated. `source_stats["himalayas"]` contains `failed_queries`.

Storage: batch upsert of two sources with the same `source_job_id` string stores two rows (can use `himalayas` plus a second source only if the Job model allows it; the model already lists `jobicy`).

CLI: `main([])` raises SystemExit or returns 2.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/notifiers/test_smtp.py tests/unit/test_cli.py tests/unit/test_pipeline.py -v`

Expected: FAIL on timeout, empty command, and/or empty status_counts

- [ ] **Step 3: Implement operations and cleanups**

Pipeline: record per-gate exclusion counts; unique fetched job count; `ended_at=datetime.now(UTC)` at finish; persist `http_statuses` from the adapter; measure source duration around the fetch loop.

CLI: build query lists once if that logic moves; pass known ids from one `known_source_job_ids` call into both resume pagination and the pipeline, or stop loading them twice. Close `HttpClient` in `finally`. Missing command: `parser.error` or print help and return 2.

Resolve regions once per job id for the whole run, not per profile. Pass resolved regions into gates; add an optional argument to `evaluate_gates` rather than resolving again.

`_write_job_batch`: load existing rows with an OR of pair filters, or load by source then filter in Python. Portable.

`pyproject.toml` dependencies add `pyyaml`. Run `uv lock` after that.

Drop `max_age_days` from the storage protocol and all callers.

Update CHANGELOG Unreleased, PLAN v0 notes if needed, SPEC §10.5 if the stored funnel keys change.

- [ ] **Step 4: Run the full check suite**

Run:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src
uv run pytest
uv run pre-commit run --all-files
```

Expected: all pass

---

## Self-review

- Spec coverage: privacy Task 1; evaluation Task 2; repeat send Task 3; fetch/resume/make/footer Task 4; gates/listings Task 5; operations Task 6. Spec updates sit in the owning task.
- Review Focus items each have a test in Tasks 1–3.
- Types: batch storage methods named above are the ones later tasks use.
- No commit steps: user commits when they ask.
