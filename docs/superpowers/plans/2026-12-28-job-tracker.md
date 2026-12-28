---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Job Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local page to mark emailed jobs good or bad and follow each application, plus a report of those verdicts.

**Architecture:** Three new tables behind the `Storage` protocol. The request guards move out of the Wingman server into one module that both local pages use. A `tracker` package builds the rows, serves them and formats the report.

**Tech Stack:** Python 3.12, SQLAlchemy, Alembic, pydantic, stdlib `http.server`, plain HTML and JavaScript.

**Spec:** [SPEC §13](../../SPEC.md), with the [tracker design](../specs/2026-12-28-job-tracker-design.md).

## Global Constraints

- [AGENTS.md](../../../AGENTS.md) applies: no live calls in tests, never read `private/`, `.env` or `profile.yaml`, logs carry counts only, mypy clean, comments say why.
- No new dependency. No dialect-specific SQL. Times stored in UTC.
- Local only: listens on `127.0.0.1`; `tracker` and `feedback` exit 2 when `GITHUB_ACTIONS=true`.
- Titles, companies, links, notes and verdicts are never logged.
- Statuses, exactly: `new`, `saved`, `applied`, `interviewing`, `offer`, `accepted`, `skipped`, `rejected`, `withdrawn`.
- Verdict: `good`, `bad` or none. Note: optional.
- No `git commit`: each task ends with the owner reviewing and committing.
- **Migration order:** until `e5f1a9c3d702` is on `main`, never point a command that migrates (`run`, `send`, `fetch`, `preview`, `dry-run`, `tracker`) at the real database. The daily workflow runs `main`, and Alembic fails on a revision it does not have. Tests use temporary databases.

## Review Focus

1. Saving a note on an `applied` job must not restart its "Applied" days (Task 1, Task 3).
2. Sent history of a profile no longer in `profile.yaml`: the row still shows, with the profile id as name and UTC dates (Task 3).
3. A sent job with no stored evaluation shows score `–` and does not break the report (Task 3, Task 4).
4. A job sent to two profiles: one status and note, two verdicts (Task 1).
5. A note or title containing markup, or a `javascript:` apply URL, stays plain text (Task 3).

---

### Task 1: Tables and storage methods

**Files:**
- Modify: `src/job_digest/storage/base.py`, `src/job_digest/storage/tables.py`, `src/job_digest/storage/sqlalchemy_store.py`, `docs/ARCHITECTURE.md` (§3, `Storage` row: add tracker data)
- Create: `migrations/versions/e5f1a9c3d702_job_tracker.py` (`down_revision` = output of `uv run alembic heads`, expected `d7a3f1c52b84`)
- Test: `tests/integration/storage_contract.py`, `tests/integration/test_sqlite.py`, `tests/integration/test_postgres.py`

**Interfaces:**
- Produces, in `storage/base.py`:

```python
TrackStatus = Literal[
    "new",
    "saved",
    "applied",
    "interviewing",
    "offer",
    "accepted",
    "skipped",
    "rejected",
    "withdrawn",
]
Verdict = Literal["good", "bad"]


class SentRow(BaseModel):  # extra="forbid"
    user_id: str
    profile_id: str
    job_id: int
    sent_at: datetime
    title: str
    company: str
    apply_url: str
    score: int | None
    matched_tier: int | None
    skills: list[str]
    verdict: Verdict | None
    status: TrackStatus
    note: str
    applied_at: datetime | None


# Storage protocol
def sent_rows(self, user_id: str) -> list[SentRow]: ...  # newest sent_at first
def set_verdict(
    self,
    user_id: str,
    profile_id: str,
    job_id: int,
    verdict: Verdict | None,
    at: datetime,
) -> None: ...
def set_tracking(
    self,
    user_id: str,
    job_id: int,
    status: TrackStatus | None,
    note: str | None,
    at: datetime,
) -> None: ...
```

- Tables (names and keys from SPEC §10.1): `job_status` (PK `user_id`, `job_id`; `status`, `note` Text, `updated_at`), `job_status_history` (PK `id`; `user_id`, `job_id`, `status`, `changed_at`; index on `user_id`, `job_id`), `job_verdicts` (PK `user_id`, `profile_id`, `job_id`; `verdict`, `updated_at`).

- [x] **Step 1: Write failing contract assertions** in `storage_contract.py`, called from both database test files:
  - `assert_sent_rows_defaults`: a sent job with no other rows gives `status == "new"`, `note == ""`, `verdict is None`, `applied_at is None`; with no evaluation, `score is None` and `skills == []`; with one, `score`, `matched_tier` (from `score_breakdown["matched_tier"]`) and `skills` (the `name` values of `matched_skills`) match it.
  - `assert_tracking_history`: set `applied` at T1, then `applied` with note `"x"` at T2: one history row, `applied_at == T1`, `note == "x"`. Then `saved` at T3 and `applied` at T4: three history rows, `applied_at == T4`. Setting `new` with note `""` on an untouched job adds no history row.
  - `assert_tracking_shared_verdict_not`: one job sent to profiles `a` and `b`: status and note equal in both rows; `set_verdict` for `a` leaves `b` as `None`; `set_verdict(..., None)` clears it.
  - `assert_sent_rows_order_and_user`: newest first; another `user_id`'s rows are absent.
  - `assert_sent_rows_utc`: `sent_at` and `applied_at` are timezone-aware and equal the UTC values written.
  - `assert_sent_rows_unscored`: an evaluation with an empty `score_breakdown` gives `score is None`, `matched_tier is None`, `skills == []` (older runs overwrote sent jobs with score 0).
- [x] **Step 1b:** Add the three new tables to the table assertions in `test_sqlite.py` and `test_postgres.py`.
- [x] **Step 2:** Run `uv run pytest tests/integration/test_sqlite.py -v`. Expected: FAIL (`sent_rows` missing).
- [x] **Step 3: Implement** tables, migration with `upgrade` and `downgrade`, and the three methods. `sent_rows` joins sent history to jobs and loads the other four tables in one query each, not per row. A history row is added only when the status differs from the current one (no row counts as `new`). `applied_at` is `changed_at` of the latest history row with status `applied`. `sent_at` and `applied_at` pass through `_ensure_utc`, as SQLite returns naive values. A breakdown may lack `matched_tier`, so use `.get`. `set_verdict(None)` deletes the row.
- [x] **Step 4:** Run `make test`, then `make test-db-stop`. Expected: all pass, Postgres included. Without Docker, run `uv run pytest` and report that Postgres was skipped.

### Task 2: Shared local server module

Start only after the current Wingman page work is committed.

**Files:**
- Create: `src/job_digest/local_server.py`
- Modify: `src/job_digest/wingman/web/server.py`
- Test: `tests/unit/test_local_server.py`; `tests/unit/wingman/web/test_server.py` stays unchanged

**Interfaces:**
- Produces:

```python
Response = tuple[int, str, bytes]
MAX_BODY_BYTES = 5 * 1024 * 1024
def json_response(status: int, data: object) -> Response
def error_response(status: int, message: str) -> Response
def authorize(method: str, path: str, headers: Mapping[str, str] | Message, *,
              port: int, token: str, token_header: str) -> Response | None
class LocalApp(Protocol):
    port: int
    def handle(self, method: str, path: str,
               headers: Mapping[str, str] | Message, body: bytes) -> Response: ...
def make_server(app: LocalApp) -> ThreadingHTTPServer
```

`authorize` returns `None` when allowed, else the 403. The token comes from the `token` query value for `GET /`, otherwise from `token_header`. `make_server` keeps the current handler: silent logging, 30 s timeout, body cap and the same response headers. `wingman.web.server` imports these and still exposes `make_server`.

- [x] **Step 1: Failing tests:** wrong `Host` → 403; missing or wrong token → 403; query token accepted only for `GET /`; header token accepted with `token_header="X-Tracker-Token"`.
- [x] **Step 2:** Run `uv run pytest tests/unit/test_local_server.py -v`. Expected: FAIL.
- [x] **Step 3:** Move the code; change no behavior.
- [x] **Step 4:** Run `uv run pytest tests/unit/test_local_server.py tests/unit/wingman tests/unit/test_cli_wingman_web.py -v`. Expected: PASS.

### Task 3: Tracker page and command

**Files:**
- Create: `src/job_digest/tracker/__init__.py`, `tracker/view.py`, `tracker/server.py`, `tracker/page.html`
- Modify: `src/job_digest/cli.py`, `docs/SECURITY.md` (§2.4), `docs/HOWTO.md` (how to run it)
- Test: `tests/unit/tracker/__init__.py`, `tests/unit/tracker/test_view.py`, `tests/unit/tracker/test_server.py`, `tests/unit/test_cli_tracker.py`

**Interfaces:**
- Consumes: Task 1 `Storage` methods; Task 2 module.
- Produces:

```python
# view.py
def table_rows(rows: Sequence[SentRow], profiles: Sequence[Profile],
               now: datetime) -> list[dict[str, Any]]
# keys: user_id, profile_id, profile, job_id, sent, title, company, url,
# score, verdict, status, note, applied_days
# server.py
class TrackerApp:  # a LocalApp
    def __init__(self, store: Storage, profiles: Sequence[Profile], token: str,
                 port: int, now: Callable[[], datetime]) -> None
```

- `view.py` rules: `sent` is the ISO date in the profile's timezone; `url` is `None` unless the scheme is `http` or `https`; `applied_days` counts calendar days in that timezone from `applied_at` to `now`, and is `None` when `applied_at` is `None` or the status is `new`, `saved` or `skipped`. An unknown profile uses its id as name and UTC. `TrackerApp` is given `lambda: datetime.now(UTC)` as `now`.
- Page updates: after a POST, update values in place, only in rows with the same `(user_id, job_id)`; never redraw the table or overwrite a focused or unsaved input; set the row message after updating. POSTs are sent one at a time, in order.
- API, token header `X-Tracker-Token`: `GET /api/rows` → `{"rows": [...], "statuses": [...]}` for every distinct `user_id` of the profiles; `POST /api/verdict` `{user_id, profile_id, job_id, verdict}`; `POST /api/tracking` `{user_id, job_id, status?, note?}`, sending only what changed. A successful POST returns the same body as `GET /api/rows`, so both rows of a shared job update.
- Command: `job-digest tracker [--port 8766]`. It checks `DATABASE_URL`, loads the profiles, calls `ensure_schema()`, then opens the store with `migrate=False`. Schema and database errors, including those from `sent_rows` at start, go through `_database_failure`; a missing or unreadable profile file (`OSError`, `ValueError`) prints one line and exits 1. It prints the URL with `secrets.token_urlsafe(32)` once, and follows `wingman-web` for a busy port and Ctrl-C.

- [x] **Step 1: Failing tests** `test_view.py`: sent 23:30 UTC shows the next day for `Asia/Kolkata`; `javascript:alert(1)` gives `url is None`; applied 3 days ago gives `3`, and `3` still when `interviewing`, `None` when back to `saved`; unknown profile id → name is the id; `score None` stays `None`.
- [x] **Step 2: Failing tests** `test_server.py` (fake store): bad token → 403; unknown status or verdict, non-integer `job_id`, note over 500 characters → 400 and nothing stored; a `job_id` or profile not in sent history → 404; a markup note comes back unchanged in JSON; a store raising `SQLAlchemyError("host.example")` → 500 whose message has the class name and not `host.example`; `page.html` contains no `innerHTML`; a saved change logs no title or note; any other exception from the store → 500 showing only its class name, with no traceback; a taken port is covered in the CLI test.
- [x] **Step 3: Failing tests** `test_cli_tracker.py`: `GITHUB_ACTIONS=true` → exit 2; missing `DATABASE_URL` → exit 1 naming the variable; busy port → exit 1 naming `--port`; missing profile file → exit 1. Every test sets `JOB_DIGEST_PROFILE` and a temporary `DATABASE_URL`, never the real ones.
- [x] **Step 4:** Run `uv run pytest tests/unit/tracker tests/unit/test_cli_tracker.py -v`. Expected: FAIL.
- [x] **Step 5: Implement.** One lock around API calls, as Wingman does. `page.html` follows the colours and controls of `wingman/web/page.html`, builds every cell with `textContent`, shows the columns of SPEC §13.1, filters by profile, status and verdict in the browser, saves verdict, status and note on change (a failed note is retried on blur), and shows "Saved" or the error on that row. A blank score or applied value shows `–`. The note input has `maxlength="500"`.
- [x] **Step 6:** SECURITY §2.4: add the tracker page to the local server guard line. HOWTO: how to start the tracker, and that the first run must come after the migration is on `main`. Run `uv run python scripts/check_docs.py docs/SECURITY.md docs/HOWTO.md docs/ARCHITECTURE.md`. Expected: pass.
- [x] **Step 7:** Run the step 4 command. Expected: PASS.
- [ ] **Step 8 (owner, only after the migration is on `main`):** Run `uv run job-digest tracker`, mark a verdict, set `applied`, add a note, reload, check all three stayed. Try each filter.

### Task 4: Feedback report

**Files:**
- Create: `src/job_digest/tracker/feedback.py`
- Modify: `src/job_digest/cli.py`, `docs/HOWTO.md`, `docs/PLAN.md` (delete the tracker item)
- Test: `tests/unit/tracker/test_feedback.py`, `tests/unit/test_cli_tracker.py`

**Interfaces:**
- Consumes: `SentRow`, `Storage.sent_rows`.
- Produces: `def format_feedback(profile_id: str, rows: Sequence[SentRow]) -> list[str]`; command `job-digest feedback [--profile ID ...]`.

Output per profile: a header with total good and bad, then three blocks (`score` in bands `70-79`, with `90-100` as the top band, highest first, `unknown` last; `role tier` by points, `none` last; `skill` by name), each line `label  good N  bad N`. The command loads every profile (or those given), calls `sent_rows` once per distinct `user_id`, and passes `format_feedback` only that profile's rows. It does not migrate (`migrate=False`); HOWTO says to run `tracker` once first. Rows with no verdict are not counted. A profile with no verdict prints `<id>: no verdicts yet`.

- [x] **Step 1: Failing tests:** scores 70 and 79 share band `70-79`; `score None` counts under `unknown`; `matched_tier None` under `none`; a row with two skills counts in both; unverdicted rows are ignored; no verdicts gives the one line. CLI: Actions → exit 2; unknown `--profile` → exit 1.
- [x] **Step 2:** Run `uv run pytest tests/unit/tracker/test_feedback.py tests/unit/test_cli_tracker.py -v`. Expected: FAIL.
- [x] **Step 3:** Implement; database errors go through `_database_failure`.
- [x] **Step 4:** HOWTO: how to read the report. Delete the tracker item from PLAN. Run `check_docs.py` on both.
- [x] **Step 5:** Run every check in README "Development". Expected: all pass.
