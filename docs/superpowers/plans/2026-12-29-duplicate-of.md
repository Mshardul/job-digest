---
role: plan
status: open
created: 2026-12-29
last_updated: 2026-12-29
---

# Mark Duplicate Jobs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store which listings are one job, and send a profile at most one of them.

**Architecture:** A nullable `jobs.duplicate_of` column. A pure function works out the originals, the pipeline writes changes on each run, and selection treats a job and its copies as one group.

**Tech Stack:** Python 3.12, SQLAlchemy, Alembic, pytest.

**Spec:** [docs/superpowers/specs/2026-12-29-duplicate-of-design.md](../specs/2026-12-29-duplicate-of-design.md)

## Global Constraints

- [AGENTS.md](../../../AGENTS.md) applies: no live calls in tests, never read `private/`, `.env`, `profile.yaml` or `review/`, logs carry counts only, mypy clean, comments say why.
- No new dependency or setting. No dialect-specific SQL.
- The window is `settings.max_age_days` (30).
- Until the migration is on `main`, never point a command that migrates (`run`, `send`, `fetch`, `preview`, `dry-run`, `tracker`) at the real database. Tests use temporary databases.
- The checkout holds other uncommitted work: edit only the lines this plan needs, and format only touched files.
- No git commits, pushes or branch changes.

## Review Focus

1. The original is closed to the profile and a copy is open: the copy is sent.
2. A listing fetched again keeps its mark.
3. A source edits a title: the listing moves group, and no copy points at a copy.
4. A listing seen later but posted earlier: the window is measured in both directions.
5. A copy sent last month, outside today's candidates, still blocks its group.

---

### Task 1: Column and storage

**Files:**
- Create: `migrations/versions/f6a2b0d4e813_job_duplicate_of.py` (`down_revision = "e5f1a9c3d702"`)
- Modify: `src/job_digest/storage/{tables,base,sqlalchemy_store}.py`, `src/job_digest/models/job.py`
- Test: `tests/integration/storage_contract.py`, wired into `test_sqlite.py` and `test_postgres.py`

**Interfaces:**
- Produces, in `storage/base.py`:
  - `Job.duplicate_of: int | None = None`
  - `DuplicateRow(id: int, company_normalized: str, title: str, posted_at: datetime, first_seen_at: datetime, duplicate_of: int | None)`, a frozen dataclass with timezone-aware times
  - `Storage.duplicate_rows() -> list[DuplicateRow]`
  - `Storage.set_duplicate_of(changes: Mapping[int, int | None]) -> None`
  - `Storage.sent_group_ids(user_id: str, profile_id: str) -> set[int]`: `duplicate_of`, or the job id when empty, for every sent job

- [ ] **Step 1: Write failing contract tests**
  - `assert_duplicate_marks_round_trip`: store two jobs; `set_duplicate_of({second: first})`; `get_job` and `duplicate_rows()` show it; `duplicate_rows()` times are aware; setting `None` clears it.
  - `assert_upsert_keeps_duplicate_mark`: mark, upsert the same listing with a new title, the mark is unchanged.
  - `assert_sent_group_ids_per_profile`: mark B as a copy of A; `add_sent` B and an unmarked C for profile `a`; `sent_group_ids` gives `{A, C}` for `a` and empty for `b`.
- [ ] **Step 2: Run** `uv run pytest tests/integration/test_sqlite.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Column with a self-referencing foreign key and an index, added with `op.batch_alter_table` so SQLite works; downgrade drops both. `duplicate_rows` selects only the six fields. Upsert never writes `duplicate_of`.
- [ ] **Step 4: Run** `make test`. Expected: PASS, including Postgres.

---

### Task 2: Marking

**Files:**
- Create: `src/job_digest/processing/duplicates.py`
- Modify: `src/job_digest/pipeline.py`
- Test: `tests/unit/processing/test_duplicates.py`, `tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: `DuplicateRow`, `duplicate_rows`, `set_duplicate_of`.
- Produces: `changed_marks(rows: Iterable[DuplicateRow], window: timedelta) -> dict[int, int | None]`, holding only rows whose mark differs.

- [ ] **Step 1: Write failing tests** (`test_duplicates.py`, window 30 days)
  - `test_copy_points_at_first_seen`: three rows with one company and title give marks on the two later ones only.
  - `test_tie_goes_to_lower_id`.
  - `test_window_limit`: 30 days apart is a copy; 30 days and 1 second is an original; a third row near the second original points at it.
  - `test_later_seen_older_posting`: 10 days earlier is a copy, 31 days earlier is not.
  - `test_cleaned_titles_match`: `Backend Engineer` and `Backend Engineer (Remote)`.
  - `test_empty_company_or_title_is_never_a_copy`.
  - `test_stale_mark_is_cleared`: a row marked but now with another title gives `{id: None}`.
  - `test_unchanged_marks_are_not_returned`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/processing/test_duplicates.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Key: `(company_normalized, normalize_title(title))`. Walk rows by `(first_seen_at, id)`; each joins the first original of its key with `abs(posted_at difference) <= window`, else becomes an original.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Write failing pipeline test** `test_run_marks_copies`: two sources return the same job; after `run_pipeline(..., evaluate=False)` the second has `duplicate_of` set; the log holds `marked duplicates: 1 changed` and no title or company.
- [ ] **Step 6: Implement** in `run_pipeline`, after the fetch block and before evaluation, on every run so stored rows are marked before any send: `changed_marks(storage.duplicate_rows(), timedelta(days=settings.max_age_days))`, then `set_duplicate_of`. Log the count only.
- [ ] **Step 7: Run** `uv run pytest tests/unit/test_pipeline.py -q`. Expected: PASS.

---

### Task 3: Send one per group, and docs

**Files:**
- Modify: `src/job_digest/processing/dedupe.py`, `src/job_digest/pipeline.py`, `src/job_digest/storage/{base,sqlalchemy_store}.py`
- Modify: `docs/SPEC.md`, `docs/DECISIONS.md`, `docs/PLAN.md`
- Test: `tests/unit/processing/test_dedupe.py`, `tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: `Job.duplicate_of`, `sent_group_ids`.
- Produces: `one_per_group(scored: list[tuple[Job, ScoreResult]], sent_groups: set[int], min_fit: int, recent_after: datetime | None = None) -> list[tuple[Job, ScoreResult]]`, replacing `drop_cross_source_duplicates`.

- [ ] **Step 1: Rewrite `test_dedupe.py`** around `one_per_group`, keeping each existing case that still applies, with marks in place of matching names:
  - same-source copies give one result;
  - a sent group drops every copy;
  - Himalayas beats a higher-scored `wwr` copy;
  - else recent beats old, then score, then date, then lower id;
  - a Himalayas copy below `min_fit` does not block a `wwr` copy at or above it;
  - a group with no copy at `min_fit` is left as it is;
  - unmarked jobs with no shared group are all kept, in their original order.
- [ ] **Step 2: Add pipeline tests**
  - `test_open_copy_is_sent_when_original_is_closed`: original region-excluded, copy eligible; the copy is sent.
  - `test_sent_copy_blocks_its_group`: after one send, a new copy from the same source is not sent on the next run.
- [ ] **Step 3: Run** `uv run pytest tests/unit/processing/test_dedupe.py tests/unit/test_pipeline.py -q`. Expected: FAIL.
- [ ] **Step 4: Implement.** Group id is `job.duplicate_of or job.id`; a job with no id is its own group. Remove `sent_job_keys` and its contract test.
- [ ] **Step 5: Update docs.** SPEC §5.4 states the design's marking and sending rules in place of the cross-source skip, keeping the richest-copy and `also_on` statements for the merge still to come; SPEC §10 lists `duplicate_of` for `jobs`. DECISIONS: "Mark duplicates with a column and send one per group", reason within 30 words: one definition of the same job for sending and later features, nothing deleted. PLAN: remove what this completes (merging same-source reposts and the skip rule), keeping richest-copy merge, `also_on` and better normalization. Set `last_updated`.
- [ ] **Step 6: Run** `make test`, `uv run mypy src`, `uv run ruff check src tests`, `uv run ruff format --check src tests migrations`, `uv run python scripts/check_docs.py`. Expected: all pass.
- [ ] **Step 7: Owner review.**
