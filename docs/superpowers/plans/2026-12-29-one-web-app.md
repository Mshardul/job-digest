---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# One Local Web App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `job-digest web` serves one page with a side menu and three tabs (Answer form, Match feedback, Jobs) that do what the two current pages do.

**Architecture:** A new `job_digest.web` package joins a shell, shared CSS and script, and one part per tab into a single HTML response. One `WebApp` checks host, token and size, then routes each API path to the Wingman or tracker handler; the database is opened on the first Jobs request.

**Tech Stack:** Python 3.12 standard library, plain HTML, CSS and JavaScript. No new dependency.

**Spec:** [docs/superpowers/specs/2026-12-29-one-web-app-design.md](../specs/2026-12-29-one-web-app-design.md)

## Global Constraints

- Command: `job-digest web [--port 8765] [--answers PATH]` and `make web [PORT=]`. `tracker`, `wingman-web`, `make tracker` and `make wingman` are removed, with no aliases.
- Listens on `127.0.0.1` only, checks `Host`, needs the per-run token, refuses when `GITHUB_ACTIONS=true`. The content security policy in `local_server.py` does not change.
- Wingman code gets no database access; tracker code never reads answers.
- Logs carry counts and exception class names only. Page code never uses `innerHTML`.
- The first tab is Answer form. Starting the app and using the Wingman tabs never touches the database.
- No new features and no visual redesign.
- **No commits.** The owner commits by hand; each task ends with a verification step.
- Tests use no live calls, and no step reads `.env`, `profile.yaml` or `private/`.

## Review Focus

1. Jobs tab is opening a slow database: reviewing a form still answers at once (Task 2).
2. Database unreachable on first Jobs open, reachable later: the next open works without a restart (Task 2).
3. Two Jobs requests arrive together before the database is open: it is opened once (Task 2).
4. Switching tabs while a Jobs save is in flight: the row still shows "Saved" or the error (Task 3, browser).
5. A narrow window: the side menu does not push tables off screen (Task 3, browser).

## File Structure

| Path | Holds |
|---|---|
| `src/job_digest/web/page.py` | Joins the parts into one page |
| `src/job_digest/web/shell.html`, `base.css`, `base.js` | Side menu, shared styles, shared helpers, tab switching |
| `src/job_digest/web/tabs/{answer,feedback,jobs}.{html,css,js}` | One tab each |
| `src/job_digest/web/app.py` | `WebApp`: checks and routing |
| `src/job_digest/web/tracker_source.py` | Opens the database on first use |
| `src/job_digest/wingman/web/api.py` | Was `server.py`: Wingman API only |
| `src/job_digest/tracker/api.py` | Was `server.py`: tracker API only |

---

### Task 1: The joined page

**Files:**
- Create: `src/job_digest/web/__init__.py`, `page.py`, `shell.html`, `base.css`, `base.js`, `tabs/answer.{html,css,js}`, `tabs/feedback.{html,css,js}`, `tabs/jobs.{html,css,js}`
- Read, unchanged until Task 2: `src/job_digest/wingman/web/page.html`, `src/job_digest/tracker/page.html`
- Test: `tests/unit/web/__init__.py`, `tests/unit/web/test_page.py`

**Interfaces:**
- Produces: `TABS: tuple[str, ...] = ("answer", "feedback", "jobs")`, `PARTS_DIR: Path`, `build_page() -> bytes` in `job_digest.web.page`.
- Script contract in `base.js`: `byId(id)`, `el(tag, cls, text)`, `copy(text) -> Promise<bool>`, `showError(id, message)`, `request(path, body) -> Promise<data | {error}>` (sends `X-Job-Digest-Token`), `registerTab(name, {onShow})`.

- [ ] **Step 1: Write the failing tests**

```python
import re

from job_digest.web.page import PARTS_DIR, TABS, build_page


def page() -> str:
    return build_page().decode()


def test_menu_and_sections_follow_tab_order() -> None:
    assert re.findall(r'data-tab="(\w+)"', page()) == list(TABS)
    assert re.findall(r'<section id="tab-(\w+)"', page()) == list(TABS)


def test_only_the_answer_tab_shows_first() -> None:
    hidden = re.findall(r'<section id="tab-(\w+)"[^>]*\bhidden\b', page())
    assert hidden == ["feedback", "jobs"]


def test_every_part_is_joined() -> None:
    text = page()
    for tab in TABS:
        for suffix in ("html", "css", "js"):
            part = (PARTS_DIR / "tabs" / f"{tab}.{suffix}").read_text("utf-8")
            assert part.strip() in text


def test_ids_are_unique() -> None:
    ids = re.findall(r'\bid="([^"]+)"', page())
    assert len(ids) == len(set(ids))


def test_tab_styles_stay_in_their_tab() -> None:
    for tab in TABS:
        css = (PARTS_DIR / "tabs" / f"{tab}.css").read_text("utf-8")
        for line in filter(str.strip, css.splitlines()):
            assert line.startswith(f"#tab-{tab} "), line


def test_no_markup_is_built_from_data() -> None:
    assert "innerHTML" not in page()


def test_nothing_is_loaded_from_elsewhere() -> None:
    assert not re.search(r"<(script|link|img)[^>]+(src|href)=", page())
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/unit/web/test_page.py -v`
Expected: FAIL, `ModuleNotFoundError: job_digest.web`

- [ ] **Step 3: Write `page.py` and `shell.html`**

`shell.html` holds the markers `/*CSS*/`, `<!--TABS-->` and `/*JS*/`. `build_page` reads the files on each call and replaces each marker once: CSS is `base.css` then each tab's; sections are each tab's HTML; script is `base.js` then each tab's script wrapped as `(() => {\n...\n})();` so tab names cannot collide. Each `tabs/*.html` is one `<section id="tab-NAME">`. CSS rules are one per line.

Side menu: `body` is a grid `200px minmax(0,1fr)`; the menu holds `<h1>Job Digest</h1>` and buttons `data-tab="answer|feedback|jobs"` labelled "Answer form", "Match feedback", "Jobs". The active button has class `on`. Under 700px wide the grid becomes one column and the buttons wrap in a row.

- [ ] **Step 4: Write `base.css` and `base.js`**

`base.css` takes the rules both current pages share (colour variables, controls, `.note`, `.wrap`, table). Clicking a menu button hides the other sections and calls that tab's `onShow`, if any.

- [ ] **Step 5: Move each page into its tab**

Move markup, styles and script as they are, with these changes:

| Tab | From | Changes |
|---|---|---|
| answer | Wingman `#review` | `profile` becomes `answer-profile`, inside the tab; error element `answer-error`; `.vote.on` scoped |
| feedback | Wingman `#lists` | error element `feedback-error`; `onShow` reloads lists and entries |
| jobs | tracker page | ids become `job-profile`, `job-status`, `job-verdict`, `job-summary`, `job-table`, `jobs-error` |

In `jobs.js`, replace the `load()` call at the end with `onShow`: load on the first show; if it failed, hide the error and try again on the next show; after a success never reload, so filters and typed notes stay. The summary reads `Loading…` while a load runs.

- [ ] **Step 6: Run the tests**

Run: `uv run pytest tests/unit/web/test_page.py -v`
Expected: 7 passed

### Task 2: One server, one command

**Files:**
- Create: `src/job_digest/web/app.py`, `src/job_digest/web/tracker_source.py`
- Rename and trim: `wingman/web/server.py` → `wingman/web/api.py`; `tracker/server.py` → `tracker/api.py`
- Delete: `wingman/web/page.html`, `tracker/page.html`
- Modify: `src/job_digest/cli.py`, `Makefile`
- Test: `tests/unit/web/test_app.py`, `tests/unit/web/test_tracker_source.py`, `tests/unit/test_cli_web.py` (replaces `test_cli_wingman_web.py`); move `tests/unit/wingman/web/test_server.py` → `test_api.py` and `tests/unit/tracker/test_server.py` → `test_api.py`; modify `tests/unit/test_cli_tracker.py`, `tests/unit/scripts/test_make_targets.py`

**Interfaces:**
- Consumes: `build_page()` from Task 1; `authorize`, `make_server`, `error_response`, `MAX_BODY_BYTES` from `job_digest.local_server`.
- Produces:
  - `WingmanApi(answers_path: Path, read: Callable[[str], FormResult])` with `PATHS = frozenset({"/api/review", "/api/feedback", "/api/lists", "/api/entries"})` and `api(method: str, path: str, body: bytes) -> Response`.
  - `TrackerApi(store: Storage, profiles: Sequence[Profile], now: Callable[[], datetime])` with `PATHS = frozenset({"/api/rows", "/api/verdict", "/api/tracking"})` and the same `api`.
  - `TrackerUnavailable(Exception)` and `LazyTracker(open_tracker: Callable[[], tuple[TrackerApi, Callable[[], None]]])` with `api(...)` and `close() -> None`, in `tracker_source.py`. The opener returns the handler and what closes its store.
  - `WebApp(wingman: WingmanApi, tracker: LazyTracker, token: str, port: int)` implementing `LocalApp`.

- [ ] **Step 1: Move the existing server tests**

Point them at `WingmanApi.api` and `TrackerApi.api` with the path and body; keep every API assertion. Move the token, host, page and body-size tests to `test_app.py` against `WebApp`, with header `X-Job-Digest-Token`.

- [ ] **Step 2: Write the failing routing and lazy-open tests**

```python
# test_app.py: `web` is a WebApp over a real WingmanApi (tmp answers file)
# and a LazyTracker whose opener appends to `opened` and returns a fake.


def test_page_and_wingman_paths_leave_the_database_closed(web, opened) -> None:
    assert call(web, "GET", "/?token=tok", token="")[0] == 200
    assert call(web, "GET", "/api/lists")[0] == 200
    assert call(web, "POST", "/api/review", {"input": "x", "profile": None})[0] == 200
    assert opened == []


def test_jobs_path_opens_the_database(web, opened) -> None:
    assert call(web, "GET", "/api/rows")[0] == 200
    assert len(opened) == 1


def test_unknown_path(web) -> None:
    assert call(web, "GET", "/api/nothing")[0] == 404


def test_answering_works_while_the_database_opens(slow_web) -> None:
    # slow_web's opener blocks on `release`; start GET /api/rows in a thread,
    # wait until the opener has started, then:
    assert call(slow_web, "GET", "/api/lists")[0] == 200
    # then set `release` and join.
```

```python
# test_tracker_source.py
def test_failure_shows_the_message_and_the_next_call_retries() -> None:
    # opener raises TrackerUnavailable("DATABASE_URL is missing") once, then works
    assert status_and_error(lazy) == (503, "DATABASE_URL is missing")
    assert lazy.api("GET", "/api/rows", b"")[0] == 200


def test_two_first_calls_open_once() -> None:
    # opener sleeps 0.05 s and counts; two threads call api together
    assert count == 1


def test_an_unexpected_failure_shows_only_its_type() -> None:
    # opener raises KeyError("secret-host")
    assert status == 503
    assert "KeyError" in error and "secret-host" not in error


def test_close_closes_only_what_was_opened() -> None:
    lazy.close()
    assert closed == 0
    lazy.api("GET", "/api/rows", b"")
    lazy.close()
    assert closed == 1
```

```python
# test_cli_web.py
def test_refuses_in_actions(capsys) -> None:
    assert main(["web"], env={"GITHUB_ACTIONS": "true"}) == 2
    assert "web refuses to run in GitHub Actions" in capsys.readouterr().err


def test_busy_port_names_the_flag(tmp_path, capsys) -> None:
    # same socket setup as today, with ["web", "--port", port, "--answers", ...]
    assert code == 1
    assert "--port" in capsys.readouterr().err


def test_old_commands_are_gone() -> None:
    for old in ("tracker", "wingman-web"):
        with pytest.raises(SystemExit):
            main([old], env={})
```

In `test_cli_tracker.py`, delete the four `tracker` tests and keep the `feedback` ones. Move the two useful cases to `test_cli_web.py` against the opener: missing `DATABASE_URL` and missing profile file raise `TrackerUnavailable`, the first naming `DATABASE_URL`.

In `test_make_targets.py`: in `TARGETS` replace `"tracker", "wingman"` with `"web"`; replace the two app-target cases with `(["web"], ["web"])` and `(["web", "PORT=9000"], ["web", "--port", "9000"])`; use `("web", "PORT", ["web", "--port"])` in the hostile-value test; add `tracker` and `wingman` to `test_old_names_are_gone`.

- [ ] **Step 3: Run the tests to see them fail**

Run: `uv run pytest tests/unit -q`
Expected: FAIL on the new imports and the `web` command

- [ ] **Step 4: Trim the two APIs**

Remove `authorize`, the page route and the size check from both. Each keeps its own lock and error handling.

- [ ] **Step 5: Write `LazyTracker` and `WebApp`**

`LazyTracker.api` opens under its own lock, keeps the result, and returns `error_response(503, message)` on `TrackerUnavailable`; any other exception gives `Could not open the job tracker (TypeName).` and logs the type name. A failed open is not cached.

`WebApp.handle`: `authorize` with `token_header="X-Job-Digest-Token"`; `GET /` returns `build_page()`; a body over `MAX_BODY_BYTES` returns 413 `The request is too large (limit 5 MB).`; then route by `PATHS`; else 404.

- [ ] **Step 6: Wire the command**

In `cli.py`, replace both parsers and both commands with `web` and `_cmd_web(args, env)`. The opener carries today's `_cmd_tracker` steps (required env var, `load_profiles`, `ensure_schema`, store, one `sent_rows` probe per user). It raises `TrackerUnavailable` with the config message for config errors and `database error (TypeName)` for database errors, closing the store if the probe fails. It does not print or log the message. Call `LazyTracker.close()` when the server stops. In the `Makefile`, replace the two targets with `web: ## Local app to answer forms and track jobs (PORT=8765)`.

- [ ] **Step 7: Verify**

Run: `make test-fast typecheck lint`
Expected: all pass

### Task 3: Documents and browser check

**Files:**
- Modify: `docs/SPEC.md` (§2.1, §12 command and target tables and the schema-upgrade paragraph, §13), `docs/WINGMAN.md` (§1, §5.1, §8 layout), `docs/SECURITY.md` (local pages), `docs/ARCHITECTURE.md`, `docs/HOWTO.md`, `docs/DECISIONS.md`, `docs/PLAN.md`, `CHANGELOG.md`, `README.md` if it names either command

- [ ] **Step 1: Update the documents**

- State the new command, side menu and tabs. The schema is upgraded by `run`, `fetch`, `send`, and by `web` when the Jobs tab is first opened.
- HOWTO: `make web`, then the tab to use. Keep the warning: with the real database, open the Jobs tab only once the schema change is on `main`. `feedback` needs the Jobs tab opened once first.
- DECISIONS, new entry, never editing the old one:

```markdown
## 2026-12-29 — One local web app replaces the separate tracker page

Later features need jobs and answers together. The code stays separate, and the database opens only when the Jobs tab is used.
```

- PLAN, under open work: "why this score" per job row, the feedback report in the app, and editing answers in the app (save on request, keeping comments and a backup; needs WINGMAN §8 changed first).
- Set `last_updated` to the day of the edit in every changed document.

- [ ] **Step 2: Run the checks**

Run: `make check`
Expected: all pass. Without Docker, run `make lint typecheck test-fast` and say which part was skipped.

- [ ] **Step 3: Check in a browser with sample data only**

Run from an empty scratch folder, so no `.env`, `profile.yaml` or `private/` is read:

```bash
cp <repo>/private.example/answers.example.yaml ./answers.yaml
DATABASE_URL=sqlite:///./scratch.db JOB_DIGEST_PROFILE="$(cat <repo>/profile.example.yaml)" \
  uv run --project <repo> job-digest web --answers ./answers.yaml
```

Check: the three tabs switch and keep typed text; Review returns cards; ticking a match shows it under Match feedback; Jobs loads with no rows; no errors in the browser console; at 600px width the menu wraps above the content. Restart without `DATABASE_URL`: Jobs shows the error, Answer form still works.

For Review Focus 4 the Jobs table needs one sent job: seed it as `seed_verdict` in `tests/unit/test_cli_tracker.py` does, into the scratch database, then change a status, switch tabs at once, and return.
