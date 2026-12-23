# Wingman Fill Build Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build guarded form filling as designed in WINGMAN §6: a host-independent core with per-host adapters, dry run by default, stop at the final screen, owner submits.

**Architecture:** `src/job_digest/wingman/fill/`. Pure parts (blockers, options, config, report, evidence) are tested with plain data and fakes. Playwright is imported dynamically in `session.py` only, so `uv run mypy src` stays clean without the `fill` group. The runner talks to the browser through a small seam, so tests use a fake browser and make no live requests.

**Spec:** [docs/WINGMAN.md](../../WINGMAN.md) §6, §7, §8. Rules: [AGENTS.md](../../../AGENTS.md). Spec wins over this plan; if they disagree, propose the spec change first. The global constraints of [the Wingman plan](2026-12-23-wingman.md) apply here too (no live calls in tests, never read `private/`, counts-only logs, Claude files change only after approval, full suite once at the end).

## Keeping this plan current

When a task is finished, set its Status below to `done` and tick every checkbox in it before starting the next. Never delete a finished task.

## Tasks

| Task | What | Gate | Status |
|---|---|---|---|
| 7 | `fill` dependency group | none | done |
| 8 | Matcher top-3 trace helper | none | done |
| 9 | `blockers.py` | none | done |
| 10 | `options.py` | Task 8 | done |
| 11 | `config.py` and `wingman.yaml` | none; rework of earlier cap work | done |
| 12 | `evidence.py` | none | done |
| 13 | Fill attempts table and store | none; rework of earlier YAML record | done |
| 14 | `report.py` | Tasks 8, 10 | done |
| 15 | `session.py` | Task 7 | done |
| 16 | First host adapter | A host passes the ARCHITECTURE §3.3 terms check and the owner supplies sanitized form HTML (same gate as the collector adapter) | open |
| 17 | `runner.py` | Tasks 9 to 15; adapter seam only, so Task 16 is not required | done |
| 18 | `fill` command | Tasks 13, 17 | open |
| 18b | `fill-stats` command | Task 13 | open |
| 19 | Operator docs and finish | Tasks 18, 18b | open |

---

### Task 7: `fill` dependency group

**Files:** Modify `pyproject.toml`.

- [x] **Step 1:** Add dependency group `fill` with Playwright (free). Check the existing `collect` group for the version pin style.
- [x] **Step 2:** `uv sync` without the group still works; `uv run mypy src` passes.

### Task 8: Matcher top-3 trace helper

**Files:** Modify `src/job_digest/wingman/matcher.py`. Test `tests/unit/wingman/test_matcher.py`.

**Interfaces:** `top_candidates(question: str, answers: AnswersFile, n: int = 3) -> Trace`, where `Trace` is a frozen dataclass holding the candidates (entry id, wording, score), highest first, and `gap` (score of the first minus the second; the first score when there is only one; 0.0 when none). Same normalization and scoring as `match_question`; `match_question` is unchanged.

- [x] **Step 1: Failing tests:** three candidates in order; fewer than three entries; gap value; an empty answers file gives no candidates and gap 0.0; same score as `match_question` for the closest wording.
- [x] **Step 2:** Implement by reusing the scoring helper; run `uv run pytest tests/unit/wingman/test_matcher.py -v`.

### Task 9: `blockers.py`

**Files:** Create `fill/blockers.py`. Test `tests/unit/wingman/fill/test_blockers.py`.

**Interfaces:** `PageState` (frozen dataclass: URL host, title, visible text snippets reduced to flags the adapter computes: `has_captcha`, `needs_login`, `is_unusual_activity`, `tab_count`, `unexpected_modal`, `redirected_off_host`, `unanswered_required: tuple[str, ...]`). `detect_blocker(state: PageState) -> Blocker | None`, where `Blocker.kind` is one of `captcha`, `login`, `unusual_activity`, `unexpected_page`, `unanswered_required`, `mismatch`. Pure; imports no Playwright.

- [x] **Step 1: Failing tests** with state dicts: each kind alone; none; priority order when several (login before the rest, so the login prompt wins); `unanswered_required` names labels only.
- [x] **Step 2:** Implement; run the tests.
- [x] **Step 3:** `Blocker.kind == "login"` is the only kind that the runner resumes in the same session (Task 17).

### Task 10: `options.py`

**Files:** Create `fill/options.py`. Test `tests/unit/wingman/fill/test_options.py`.

**Interfaces:** `pick_option(stored: str, labels: Sequence[str]) -> OptionPick`, where the result holds the chosen label or `None` and the outcome (`MATCH` or `UNSURE`). It matches the stored answer against each label with the §5 matcher rules. It picks only when exactly one label scores `MATCH` and none ties. Empty `labels` gives `UNSURE`.

- [x] **Step 1: Failing tests:** "Yes" among "Yes"/"No"; a dropdown of countries; two equal labels tie so `UNSURE`; nothing close so `UNSURE`; the accepted trade-off that a negated label scores like the original (the owner reviews).
- [x] **Step 2:** Implement; run the tests.

### Task 11: `config.py` and `wingman.yaml`

No daily cap exists (WINGMAN §6). If `fill/cap.py` or `test_cap.py` exist from an earlier version of this plan, delete them.

**Files:** Create `fill/config.py`, `private.example/wingman.example.yaml`. Test `tests/unit/wingman/fill/test_config.py`.

**Interfaces:** `WingmanConfig` (pydantic: `profile: str` required; `humanizer: Literal["careful", "normal", "fast"] = "normal"`; unknown keys refused). `load_config(path) -> WingmanConfig`. A missing file, a missing `profile` or a bad value is an error that names the key and never echoes file contents. `database_url() -> str` reads `WINGMAN_DATABASE_URL` from the environment and, when it is missing, raises an error that tells the owner which variable to set (no fallback to `DATABASE_URL`).

- [x] **Step 1: Failing tests:** valid file; default humanizer `normal`; missing file; missing `profile`; bad `humanizer` names the key; unknown key refused; `database_url` with the variable set and unset (no fallback to `DATABASE_URL`).
- [x] **Step 2:** Implement and add the neutral example file; run the tests.

### Task 12: `evidence.py`

**Files:** Create `fill/evidence.py`. Test `tests/unit/wingman/fill/test_evidence.py`.

**Interfaces:** `EvidenceStore(root: Path, session_id: str, clock: Callable[[], datetime])`. `write(name, data)` writes only under `root/<session_id>/` and rejects names that escape it. `purge(max_age_days: int = 30)` deletes files older than the limit across all sessions, and removes emptied session folders. The clock is injected; tests use a fake clock and `tmp_path`.

- [x] **Step 1: Failing tests:** write stays inside the root; `../x` and absolute names are refused; purge removes a 31-day-old file and keeps a 29-day-old one; empty folders are removed; purge ignores files outside the root.
- [x] **Step 2:** Implement; run the tests.

### Task 13: Fill attempts table and store

Replaces the earlier YAML session record: attempts go to the database (WINGMAN §6 Fill attempts). If `fill/outcome.py` or `test_outcome.py` exist from an earlier version, replace them with the files below.

**Files:** Modify `src/job_digest/storage/tables.py` (table `fill_attempts`), add an Alembic migration under `migrations/versions/`, `.env.example` (`WINGMAN_DATABASE_URL`, same value as `DATABASE_URL`), `src/job_digest/redaction.py` (mask `WINGMAN_DATABASE_URL` like `DATABASE_URL`). Create `fill/store.py`. Tests `tests/unit/wingman/fill/test_store.py` (SQLite) and `tests/integration/` (Postgres, following the existing storage tests).

**Interfaces:** `Outcome = Literal["applied", "skipped", "pause", "quit"]`. `FillAttempt` (frozen dataclass): `user_id`, `profile_id`, `job_id: int`, `run_id: str` (UTC start of the run), `host`, `live: bool`, `outcome`, `started_at`, `ended_at` (UTC), `humanizer: str | None`, `seed: int | None`, `fields_match`, `fields_unsure`, `fields_no_match: int`, `blockers: tuple[str, ...]`. No answer, label or form text field exists. Table columns mirror it, with an autoincrement `id` primary key and an index on `(user_id, profile_id, job_id)`; blocker kinds are JSON. Portable column types only, no dialect-specific SQL. `FillStore(engine)`: `add(attempt)`; `ensure_schema` is run with the URL from `database_url()` before the first write. A failed write raises a clear error (the runner stops on it).

- [x] **Step 1: Failing tests:** add and read back; unknown outcome refused; `live=False` with a seed is refused; no field can carry text (assert the dataclass fields); migration upgrades and downgrades on SQLite; the same on Postgres in the integration folder.
- [x] **Step 2:** Implement; run only these tests.

### Task 14: `report.py`

**Files:** Create `fill/report.py`. Test `tests/unit/wingman/fill/test_report.py`.

**Interfaces:** `FieldResult` (label, required, outcome, entry id or `None`, score, planned answer or `None`). `write_report(directory: Path, job_id: str, fields: Sequence[FieldResult]) -> Path` writes `<job_id>.yaml`; `job_id` must match a safe pattern, and no title or company field exists in the model.

- [x] **Step 1: Failing tests:** file name and fields; an unsafe `job_id` is refused; rewriting the same job replaces the file.
- [x] **Step 2:** Implement; run the tests.

### Task 15: `session.py`

**Files:** Create `fill/session.py`. Test `tests/unit/wingman/fill/test_session.py`.

**Interfaces:** A `Browser` protocol (the seam the runner uses): `open(url)`, `page_state() -> PageState`, `fields() -> Sequence[FormField]`, `type_text(field, action)`, `select_option(field, label)`, `read_value(field) -> str`, `screenshot() -> bytes`, `dom() -> str`. `PlaywrightBrowser` implements it with Playwright imported dynamically, a headed Chromium, a fresh profile kept for the whole run, one tab, and nothing saved to disk at the end. It refuses to start when `GITHUB_ACTIONS=true`.

- [x] **Step 1: Failing tests:** the refusal in Actions; the module imports without Playwright installed; a missing group gives an error that tells the owner to run `uv sync --group fill`.
- [x] **Step 2:** Implement. No live browser test; the class is exercised by the owner by hand.

### Task 16: First host adapter

Gate: a host passes the terms check and the owner supplies sanitized form HTML. Not started until then.

**Files:** Create `fill/hosts/<host>.py`, fixtures under `tests/fixtures/`. Record the terms finding in WINGMAN §4 first.

- [ ] **Step 1:** Terms check and robots check for the host; write the finding into WINGMAN §4; add the host to the allowlist.
- [ ] **Step 2: Failing tests** over the fixture: field extraction (label, type, required, option labels), final-screen detection, login wall detection.
- [ ] **Step 3:** Implement the adapter; run its tests.

### Task 17: `runner.py`

If `fill/runner.py` exists from an earlier version, rework it to this interface. **Files:** `fill/runner.py`. Test `tests/unit/wingman/fill/test_runner.py`, using a fake `Browser` and a fake `FillStore`.

**Interfaces:** `run_session(jobs: Sequence[JobRef], browser, answers, humanizer, mode, store, evidence, clock) -> list[Outcome]`, where `JobRef` holds `job_id`, the apply URL and the `user_id`/`profile_id`, and `mode` is `dry` or `live`. One browser session serves all jobs; the humanizer's job delay (§7, keyed by job id) runs between jobs in a live run. Per job: open; check blockers; for each field, match (text fields with `match_question`, option fields with `pick_option`); `MATCH` and `trust == high` types without asking, anything else asks first; `UNSURE` and `NO MATCH` pause and are appended to `unmatched.yaml`; at the final screen run the cross-check and treat a mismatch as a blocker; then stop, never click submit, and ask the owner for the outcome. A `login` blocker alerts, waits, and resumes in the same session, and a new host asks again; the other blockers wait for the owner and never retry. Live typing goes through the humanizer, keyed by field label. After each job build a `FillAttempt` (host, field counts by outcome, blocker kinds, times, humanizer profile and seed) and `store.add` it; if that raises, tell the owner and start no further job. Dry runs write the report; both modes write an attempt. Evidence is written on error only.

- [x] **Step 1: Failing tests:** dry run types nothing, writes a report and an attempt with `live=False`; live run types in humanizer order and stores humanizer profile and `seed`; `trust` high types without asking and others ask; `UNSURE` and `NO MATCH` pause and reach `unmatched.yaml`; a mismatch at the final screen is a blocker; the fake browser never receives a submit call; a login blocker resumes the same session and a second host asks again; one session handles several jobs with the job delay between them; a failing store stops the run before the next job; the attempt holds no form text.
- [x] **Step 2:** Implement; run only these tests.
- [x] **Step 3:** Check that logs from the run contain counts only (a test captures the log output).

### Task 18: `fill` command

**Files:** Modify `src/job_digest/cli.py`. Test `tests/unit/test_cli_fill.py`.

**Interfaces:** `job-digest fill JOB [JOB ...] [--live] [--answers PATH]` (WINGMAN §6 Command). `JOB` resolves like `explain` (job id or exact listing or apply URL); an unstored job is an error before anything opens. It refuses in GitHub Actions, defaults to a dry run, loads `private/wingman.yaml` (profile and humanizer come from there), takes `user_id` from that profile, reads `WINGMAN_DATABASE_URL`, purges old evidence at the start, and exits cleanly on `quit`. No `--cap`, `--profile` or `--humanizer` flags.

- [ ] **Step 1: Failing tests:** refusal in Actions; dry run is the default; `--live` is explicit; an unstored job is refused before a browser starts; a missing `WINGMAN_DATABASE_URL` names the variable; an unknown `humanizer` in the config fails loudly and names the key; several jobs share one session.
- [ ] **Step 2:** Implement; run only these tests.

### Task 18b: `fill-stats` command

**Files:** Create `fill/stats.py`; modify `src/job_digest/cli.py`. Test `tests/unit/wingman/fill/test_stats.py`.

**Interfaces:** `job-digest fill-stats`: read-only. Prints attempts and outcomes per host, and per company (company from the `jobs` table by `job_id`), plus totals for live and dry runs. Refuses in GitHub Actions. Logs carry counts only; the printed company names are content, hence the refusal.

- [ ] **Step 1: Failing tests** on a temp SQLite database: counts per host; counts per company through the join; live and dry shown apart; an empty table prints zeros; refusal in Actions.
- [ ] **Step 2:** Implement; run only these tests.

### Task 19: Operator docs and finish

**Files:** Modify `docs/HOWTO.md` (operator steps only), `docs/WINGMAN.md` if the build changed anything agreed, `docs/PLAN.md` (delete the finished Wingman fill item), `README.md` if the commands list changes.

- [ ] **Step 1:** HOWTO steps: install the `fill` group, create `private/wingman.yaml`, set `WINGMAN_DATABASE_URL` (same value as `DATABASE_URL`), run a dry run, read the report, run `--live`, log in when prompted, review and submit by hand, read `fill-stats`.
- [ ] **Step 2:** Bump `last_updated` on each touched doc; `uv run python scripts/check_docs.py` on them.
- [ ] **Step 3:** Run the full suite once (README Development) and hand the work to the owner for review.
