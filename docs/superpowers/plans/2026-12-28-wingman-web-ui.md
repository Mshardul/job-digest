---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Wingman Web Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web page that turns a form (pasted questions, pasted HTML or a Greenhouse link) into questions with prepared answers to copy, and collects match feedback.

**Architecture:** New subpackage `job_digest.wingman.web`. Pure parts (review rows, feedback lists, HTML parser, Greenhouse mapping) are separate from a thin `http.server` layer whose request handling is a plain function, so tests open no socket and make no request.

**Tech Stack:** Python 3.12 standard library (`http.server`, `html.parser`, `secrets`), pydantic, PyYAML, httpx. No new dependency.

**Spec:** [the design](../specs/2026-12-28-wingman-web-ui-design.md); after Task 1, [WINGMAN.md](../../WINGMAN.md) wins over this plan.

## Global Constraints

- [AGENTS.md](../../../AGENTS.md) applies: no live calls in tests, never read `private/`, logs carry counts only, mypy clean, comments say why.
- No git commits: the owner commits. No new dependency.
- The server listens on `127.0.0.1` only, checks `Host`, requires a per-run token, and refuses when `GITHUB_ACTIONS=true`.
- The parser and the Greenhouse reader never keep a field's value.
- Feedback files hold question wording, entry id and score, never an answer.
- Page text is set with `textContent` only; `innerHTML` never appears in `page.html` (icons are cloned from a `<template>`).
- `himalayas.app` stays denied.

## Review Focus

1. Labels carrying a required marker ("First name *"): the marker is stripped and `required` is true (Task 4).
2. Input that yields no questions (wrong HTML fragment, blank paste): the page says so, not an empty screen (Task 3).
3. `answers.yaml` edited into an invalid state while the server runs: the error names the entry; the server keeps running (Task 3).
4. The same label twice on one form: both rows show; the lists keep one (Tasks 3, 4).
5. Port already in use: a one-line error naming `--port`, no traceback (Task 3).

---

### Task 1: Spec and decisions

**Files:** Modify `docs/WINGMAN.md`, `docs/SPEC.md`, `docs/SECURITY.md`, `docs/DECISIONS.md`, `docs/PLAN.md`.

- [x] **Step 1: WINGMAN.** §1: add the web page to scope; narrow "fetching a page during an application" to allow reading questions from a pasted link; remove the Streamlit dashboard from §8 Deferred. Add a section "Web page" after §5 with the design's Input, Review page, Feedback lists and Safety content (command: `job-digest wingman-web [--port 8765] [--answers PATH]`). §4: record the Greenhouse finding: questions come from the public Job Board API `GET boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}?questions=true`, no login; its robots.txt disallows only `/embed/`; no terms restricting third-party reads were found in the API docs, which describe it for building careers pages; MyGreenhouse is never used. §6: state that filling has no adapter and is not being built now. §8: add `web/` to the layout.
- [x] **Step 2:** SPEC §12: add the `wingman-web` row. SECURITY §2.4: one line for the local server guards.
- [x] **Step 3:** DECISIONS: "Answer forms in a local page before filling them" and "Read Greenhouse questions through its public job API" (reason ≤30 words each).
- [x] **Step 4:** PLAN item 4: replace the fill bullets with this plan; move fill (command, `fill-stats`, adapters) to "Later".
- [x] **Step 5:** Bump `last_updated`; run `uv run python scripts/check_docs.py docs/WINGMAN.md docs/SPEC.md docs/SECURITY.md docs/DECISIONS.md docs/PLAN.md`. Expected: pass.

### Task 2: Review rows and feedback lists

**Files:** Create `src/job_digest/wingman/web/__init__.py`, `web/review.py`, `web/lists.py`; modify `wingman/matcher.py`, `wingman/questions.py`. Tests `tests/unit/wingman/web/test_review.py`, `test_lists.py`.

**Interfaces:**
- Consumes: `match_question`, `top_candidates`, `AnswersFile`, `pick_option`.
- Produces:
  - `CollectedQuestion.options: list[str]` (default empty).
  - `matcher.question_key(question: str) -> str` (rename of `_key`), `matcher.answer_for(entry, profile) -> str` (rename of `_answer_for`).
  - `Row` (frozen dataclass): `question: str`, `required: bool`, `options: tuple[str, ...]`, `picked_option: str | None`, `entry_id: str | None`, `wording: str | None`, `score: float`, `unsure: bool`, `exact: bool`, `answer: str`.
  - `build_rows(questions: Sequence[CollectedQuestion], answers: AnswersFile, profile: str | None) -> list[Row]`
  - `profile_ids(answers: AnswersFile) -> list[str]` (sorted union of `profiles` keys).
  - `FeedbackStore(directory: Path)`: `accept(question, entry_id, score)`, `reject(question, entry_id: str | None, score)`, `assign(question, entry_id)`, `move(question)`, `remove(question)`, `read() -> dict[str, list[dict[str, object]]]` with keys `accepted`, `rejected`. Files `accepted.yaml`, `rejected.yaml`.

- [x] **Step 1: Failing tests** `test_review.py`:
  - `test_match_shows_answer`: `unsure is False`, `exact is True` for the stored wording.
  - `test_low_score_still_shows_closest_answer`: a partly shared question gives `unsure is True` and `answer == entry.answer`.
  - `test_no_shared_words_shows_nothing`: score 0.0 gives `entry_id is None`, `answer == ""`.
  - `test_profile_override_used`; `test_option_picked_from_answer`: options `["Yes","No"]`, answer `"No"`, `picked_option == "No"`; `test_profile_ids_sorted`.
- [x] **Step 2: Failing tests** `test_lists.py`: accept writes `{question, entry, score}` only; a repeat by `question_key` is kept once; reject then accept moves it (one list at a time); `assign` moves a rejected question to accepted under the given entry; `move` switches lists; `remove` deletes from either; missing directory is created; `exact` questions are the caller's concern (Task 3).
- [x] **Step 3:** Run `uv run pytest tests/unit/wingman/web -v`. Expected: FAIL (module missing).
- [x] **Step 4:** Implement. `unsure` is `outcome != "match"`; the closest entry and its score come from `top_candidates(n=1)`.
- [x] **Step 5:** Run `uv run pytest tests/unit/wingman -v`. Expected: PASS.

### Task 3: Server, page and command (pasted text)

**Files:** Create `web/inputs.py`, `web/server.py`, `web/page.html`; modify `src/job_digest/cli.py`. Tests `tests/unit/wingman/web/test_server.py`, `tests/unit/test_cli_wingman_web.py`.

**Interfaces:**
- Consumes: Task 2.
- Produces:
  - `FormResult` (frozen dataclass): `questions: list[CollectedQuestion]`, `notes: tuple[str, ...]`.
  - `read_input(text: str) -> FormResult`; `detect_kind(text: str) -> Literal["url", "html", "text"]` (`url`: one line starting `http://` or `https://`; `html`: starts with `<`). Until Tasks 4 and 5, `html` and `url` raise `InputError` with "not supported yet".
  - `App(answers_path: Path, token: str, port: int, read: Callable[[str], FormResult])`, `App.handle(method: str, path: str, headers: Mapping[str, str], body: bytes) -> tuple[int, str, bytes]` (status, content type, body).
  - `serve(app: App) -> None`.
  - CLI `job-digest wingman-web [--port 8765] [--answers PATH]`.

Routes: `GET /?token=T` page; `POST /api/review` `{input, profile}` → `{rows, notes, profiles}`; `GET /api/lists`; `POST /api/feedback` `{action: "accept"|"reject"|"assign"|"move"|"remove", question, entry_id, score}`; `GET /api/entries` → `[{id, question}]`. API routes read the token from `X-Wingman-Token`. Answers are loaded on every review. Feedback goes to `<answers dir>/review/`.

- [x] **Step 1: Failing tests** `test_server.py`:
  - wrong or missing token → 403; `Host: evil.example` → 403; `127.0.0.1:<port>` and `localhost:<port>` pass.
  - review of two text lines returns two rows; the same line twice returns two rows.
  - blank input → 200 with no rows and a note "No questions found".
  - invalid answers file → 422 whose message names the entry id and holds no answer text.
  - body over 5 MB → 413; bad JSON → 400; unknown path → 404.
  - accept on an exact match writes nothing; reject writes to `rejected.yaml`.
  - a review adds each question with no closest entry to `rejected.yaml`, and drops listed questions that now match exactly.
  - `page.html` contains no `innerHTML`.
- [x] **Step 2: Failing tests** `test_cli_wingman_web.py`: refuses with `GITHUB_ACTIONS=true` (exit 2); a busy port prints one line naming `--port` (exit 1); logs hold no token and no question text.
- [x] **Step 3:** Run both files. Expected: FAIL.
- [x] **Step 4:** Implement. Token from `secrets.token_urlsafe(32)`, compared with `secrets.compare_digest`. Override `log_message` to do nothing: the default line prints the URL with the token. The command prints the full URL once.
  - Page, one column, light and dark: input box, Review button, profile picker. One compact row per question in form order: question and copy icon, coloured left edge when unsure or missing; click or Enter opens closest wording, score chip (number only; colour gives status, word in `title` and `aria-label`), tick and cross (not on exact or no-entry rows), options with the picked one highlighted, answer textarea sized to its text.
  - Second view: one table (checkbox, question, entry picker, score, list), filter All/Accepted/Rejected, select all, and Copy for AI, Move to other list, Remove. Picking an entry calls `assign`.
  - Copy for AI text: `Update private/answers.yaml.`, then `Add as variants of the entry:` and `No good match; ask me for the answer:` sections, one line per checked row: `- "question" -> entry-id (0.67)`, `new question` when there is no entry. Empty sections are left out.
- [x] **Step 5:** Run `uv run pytest tests/unit/wingman tests/unit/test_cli_wingman_web.py -v`. Expected: PASS.
- [ ] **Step 6 (owner):** Owner tries it: `uv run job-digest wingman-web`, open the printed URL, paste three questions, edit and copy an answer, tick, cross, check the lists view.

### Task 4: HTML parser

**Files:** Create `web/html_form.py`; modify `web/inputs.py`. Test `tests/unit/wingman/web/test_html_form.py`, fixtures `tests/fixtures/forms/*.html` (hand-written, neutral).

**Interfaces:**
- Produces: `parse_form(html: str) -> FormResult`; `read_input` uses it for `html`.

- [x] **Step 1: Failing tests**, one per case:
  - `label[for=id]`, a wrapping `label`, `aria-label`, `aria-labelledby`, and `placeholder` as the last fallback each yield the label.
  - `select` options become `options` (the empty placeholder option is dropped); a radio group under `fieldset`/`legend` is one question with its labels as options; a lone checkbox is one question.
  - `required` and `aria-required="true"` set `required`; `"First name *"` gives label `"First name"`, `required True`.
  - `hidden`, `submit`, `button`, `password` inputs are skipped; `file` is kept with `field_type "file"`.
  - a pre-filled `value`, textarea body and `selected` option appear nowhere in the result (assert the string is absent from `repr`).
  - `<iframe>` adds a note telling the owner to copy from inside the frame; no fields gives the note "No questions found".
  - `<script>` and `<style>` text never becomes a label; a duplicated label gives two questions.
  - a `select` with no options in the markup adds a note that dropdown options may be missing.
- [x] **Step 2:** Run. Expected: FAIL.
- [x] **Step 3:** Implement with `html.parser.HTMLParser`: collect controls and label texts in one pass, join them afterwards (a `for` label may come after its control).
- [x] **Step 4:** Run `uv run pytest tests/unit/wingman/web -v`. Expected: PASS.
- [ ] **Step 5:** Owner pastes HTML from two real forms and reports missed or wrong labels. Each miss gets a neutral fixture and a test before the fix.

### Task 5: Greenhouse link reader

**Files:** Create `web/greenhouse.py`; modify `web/inputs.py`, `wingman/guards.py`, `docs/HOWTO.md`, `.claude/skills/wingman/SKILL.md` only if the owner approves that edit. Test `tests/unit/wingman/web/test_greenhouse.py`, fixture `tests/fixtures/forms/greenhouse_job.json`; update `tests/unit/wingman/test_guards.py` for the allowlist.

**Interfaces:**
- Produces:
  - `parse_job_url(url: str) -> tuple[str, str]` (board token, job id) for `https://boards.greenhouse.io/{board}/jobs/{id}` and `https://job-boards.greenhouse.io/{board}/jobs/{id}`; query strings ignored.
  - `fetch_questions(url: str, *, get: Callable[[str], tuple[str, str]], fetch_robots: Callable[[str], str | None], sleep: Callable[[float], None], rng: random.Random) -> FormResult`, where `get` returns (final URL, body).
  - `ALLOWED_HOSTS = frozenset({"boards-api.greenhouse.io"})`.

Type mapping: `input_file`→`file`, `input_text`→`text`, `textarea`→`textarea`, `multi_value_single_select`→`select`, `multi_value_multi_select`→`checkbox`, `input_hidden` skipped. A question's type is its first non-hidden field. Read `questions`, `location_questions` and `demographic_questions.questions` (options from `answer_options[].label`). `compliance` has no documented shape: add a note that equal-opportunity questions are not listed.

- [ ] **Step 1: Failing tests:** both URL shapes parse; `http`, another host, `himalayas.app`, a `?gh_jid=` employer URL and a board token with `/` or `.` are refused with a message suggesting pasted HTML; the request URL is exactly the API URL with `?questions=true`; robots disallow or unreadable refuses before `get`; a final URL off the allowlist refuses; the jitter sleep runs once before `get`; the mapping above on the fixture; a non-JSON or 404 body gives `InputError`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement; reuse `check_robots`, `check_final_url`, `jitter_seconds`, `default_fetch_robots`, `USER_AGENT`. The default `get` is `httpx.get` with a 10 s timeout.
- [ ] **Step 4:** HOWTO §5: start the page, the three kinds of input, how to copy outerHTML, where the lists are. Run `check_docs.py` on it.
- [ ] **Step 5:** Run the full checks in README Development once. Expected: all pass. Owner tries one real Greenhouse link.
