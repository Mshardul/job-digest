# Apply Helper (v1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A private answers bank plus a Claude skill that matches a form's questions to it, and a small guarded Playwright collector that builds the first question set once per source.

**Architecture:** Typed, tested code lives in `src/job_digest/apply_helper/` (answers model, question model, guards, collector, per-source adapters); the skill is a thin Markdown file over a gitignored `private/answers.yaml`. The browser only fetches HTML; adapters parse it with pure functions, so tests use sanitized fixture HTML and never launch a browser.

**Tech Stack:** Python 3.12, pydantic, PyYAML, `urllib.robotparser`, Playwright (optional dependency group `collect`), pytest.

**Spec:** [docs/superpowers/specs/2026-12-22-apply-helper-design.md](../specs/2026-12-22-apply-helper-design.md)

**Deviation from the design, needs owner approval:** design §5.2 puts the collector in `scripts/collect_questions/`. This plan puts it in `src/job_digest/apply_helper/` and runs it as `python -m job_digest.apply_helper.collect`, because `mypy src` and the tests-mirror-source rule only cover `src/`, and the guards are the part that must not break. No new `job-digest` command is added, so SPEC §12 is untouched.

## Global Constraints

- Work from the spec: SPEC and PLAN are updated first (Task 1), before code (AGENTS rule 1).
- No live network calls in tests; fixtures under `tests/fixtures/` only (rule 4).
- No private data committed: examples use neutral values (rule 5).
- Logs carry counts only; the collector refuses to run when `GITHUB_ACTIONS=true` (rule 7).
- Free only; Playwright sits in an optional group so CI and the digest install do not pull it (rule 8).
- Python 3.12, type hints everywhere, mypy clean; tests mirror the source layout under `tests/unit/`.
- Himalayas is never fetched, and its host is on a hard deny list.
- Claude files (`AGENTS.md`, `.claude/skills/...`): show the exact change to the owner and get approval before writing it.
- Do not run git commands. The owner stages and commits.
- Run targeted tests per task; run the full checks once, in Task 8.

## Review Focus

1. robots.txt unreachable, 5xx or unparsable: the collector refuses (fails closed).
2. A page that redirects off the allowlist, or to Himalayas: refuse after navigation, not only before.
3. Lookalike hosts (`evilgreenhouse.io`, `greenhouse.io.evil.com`) must not match an allowlisted `greenhouse.io`; real subdomains must.
4. A malformed answers file (duplicate ids, unknown `kind`, empty answer): the error names the entry id and never echoes answer text.
5. `GITHUB_ACTIONS=true`: refuse before any robots fetch or browser launch; adapters return labels and field types only, never field values.

---

### Task 1: Spec and plan first

**Files:**
- Modify: `docs/SPEC.md` (new §14; edit §2.2), `docs/PLAN.md` ("Later" entry), `docs/SECURITY.md` (§1 list, §1.1, §2.1 hook text)

- [ ] **Step 1:** SPEC §14 "Apply helper": purpose, non-goals (no form filling, login, submit, URL fetching during an application), the `private/` folder, the answers file fields from design §5.3, the collector guards from design §5.5 (allowlist, robots.txt, jitter 2–5 s, Actions refusal, Himalayas deny), and the later steps 2–4 from design §8. In §2.2, note the apply helper is no longer deferred.
- [ ] **Step 2:** PLAN.md: replace the "Apply helper" bullet in "Later" with a short pointer to SPEC §14 and add an "Apply helper v1" increment line.
- [ ] **Step 3:** SECURITY.md: add `private/` (answers, CV, collected questions) to §1 and the blocked-file hook to §2.1.
- [ ] **Step 4:** Show the owner the SPEC §14 text for approval before moving on. Nothing below starts until it is approved.

### Task 2: Guard the `private/` folder

**Files:**
- Modify: `.gitignore`, `scripts/block_private_files.py`, `AGENTS.md` (rules 5 and 6; needs approval)
- Create: `tests/unit/test_block_private_files.py`

**Interfaces:**
- Produces: `is_blocked(path: str) -> bool` also returns True for any path whose first part is `private`.

- [ ] **Step 1: Write the failing test** loading the script by path with `importlib.util.spec_from_file_location`. Assertions: `is_blocked("private/answers.yaml")`, `is_blocked("private/questions/x.yaml")`, `is_blocked("private/cv.pdf")` are True; `is_blocked("private.example/answers.example.yaml")` and `is_blocked("profile.example.yaml")` are False; `is_blocked("review/a.csv")` stays True.
- [ ] **Step 2:** Run `uv run pytest tests/unit/test_block_private_files.py -v`. Expected: FAIL on the `private/` cases.
- [ ] **Step 3:** In `is_blocked`, return True when `parts.parts[:1] == ("private",)`. Add `/private/` to `.gitignore` under the private-data block.
- [ ] **Step 4:** Run the same test. Expected: PASS.
- [ ] **Step 5:** AGENTS.md: add `private/` to rule 5's list and add one sentence to rule 6: the apply-helper skill may read `private/answers.yaml` when the owner invokes it; `.env`, `profile.yaml` and databases stay off limits. Show the diff and get approval first.

### Task 3: Answers model and example file

**Files:**
- Create: `src/job_digest/apply_helper/__init__.py`, `src/job_digest/apply_helper/answers.py`, `private.example/answers.example.yaml`, `tests/unit/apply_helper/__init__.py`, `tests/unit/apply_helper/test_answers.py`

**Interfaces:**
- Produces:
  - `class AnswerEntry(BaseModel)`: `id: str` (pattern `^[a-z][a-z0-9-]*$`), `question: str`, `variants: list[str] = []`, `kind: Literal["fact", "choice", "narrative"]`, `answer: str` (non-blank), `profiles: dict[str, str] = {}`, `seen_on: list[str] = []`.
  - `class AnswersFile(BaseModel)`: `entries: list[AnswerEntry]`, ids unique.
  - `load_answers(path: Path) -> AnswersFile`; raises `AnswersError(ValueError)` whose message names entry ids and file path but never an answer value.

- [ ] **Step 1: Write the failing tests:** `test_example_file_is_valid` (loads `private.example/answers.example.yaml`, expects at least 5 entries covering all three kinds); `test_duplicate_ids_rejected` (error message contains the id); `test_blank_answer_rejected`; `test_unknown_kind_rejected`; `test_error_never_contains_answer_text` (answer `"SECRET-VALUE"` in a bad entry; assert it is absent from `str(exc)`).
- [ ] **Step 2:** Run `uv run pytest tests/unit/apply_helper/test_answers.py -v`. Expected: FAIL, module missing.
- [ ] **Step 3:** Implement the models and `load_answers` in `answers.py` with `yaml.safe_load`; convert pydantic errors to `AnswersError` using each error's `loc` only, not its input. Write the example with neutral values (for example `notice-period`, `work-authorization`, `portfolio-link`, `why-this-company` as `narrative`).
- [ ] **Step 4:** Run the same tests. Expected: PASS.

### Task 4: Collected-question model and writer

**Files:**
- Create: `src/job_digest/apply_helper/questions.py`, `tests/unit/apply_helper/test_questions.py`

**Interfaces:**
- Produces:
  - `class CollectedQuestion(BaseModel)`: `label: str`, `field_type: Literal["text", "textarea", "select", "radio", "checkbox", "file", "other"]`, `required: bool`. No value field exists.
  - `write_questions(source: str, questions: list[CollectedQuestion], out_dir: Path) -> Path` writes `out_dir/<source>.yaml`, creating `out_dir`; merges with an existing file by `label` without duplicates; returns the path.

- [ ] **Step 1: Write the failing tests:** `test_writes_labels_and_types`; `test_second_write_merges_without_duplicates`; `test_model_has_no_value_field` (assert `"value" not in CollectedQuestion.model_fields`).
- [ ] **Step 2:** Run `uv run pytest tests/unit/apply_helper/test_questions.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement with `yaml.safe_dump`, sorted by first-seen order.
- [ ] **Step 4:** Run the same tests. Expected: PASS.

### Task 5: Collector guards

**Files:**
- Create: `src/job_digest/apply_helper/guards.py`, `tests/unit/apply_helper/test_guards.py`

**Interfaces:**
- Produces:
  - `DENIED_HOSTS: frozenset[str]` containing `himalayas.app`.
  - `ALLOWED_HOSTS: frozenset[str]` (empty until Task 7 adds the first source).
  - `class GuardError(Exception)`.
  - `host_allowed(url: str, allowed: frozenset[str] = ALLOWED_HOSTS) -> bool`: host equals an allowed entry or ends with `"." + entry`; false for any host equal to or under a denied host, and for non-http(s) URLs.
  - `check_robots(url: str, fetch_robots: Callable[[str], str | None], user_agent: str) -> None`: raises `GuardError` when robots text is `None` (unreachable), unparsable, or disallows the path; uses `urllib.robotparser.RobotFileParser.parse`.
  - `refuse_in_actions(env: Mapping[str, str]) -> None`: raises `GuardError` when `env.get("GITHUB_ACTIONS") == "true"`.
  - `jitter_seconds(rng: random.Random) -> float`: uniform in [2.0, 5.0].
  - `check_final_url(final_url: str, allowed: frozenset[str] = ALLOWED_HOSTS) -> None`: raises `GuardError` when the post-navigation URL fails `host_allowed`.

- [ ] **Step 1: Write the failing tests**, each with a one-line `allowed={"greenhouse.io"}` override: `test_subdomain_allowed` (`boards.greenhouse.io`); `test_lookalike_rejected` (`evilgreenhouse.io`, `greenhouse.io.evil.com`); `test_himalayas_denied_even_if_allowlisted` (allowed includes `himalayas.app`, still rejected, also `www.himalayas.app`); `test_non_http_rejected`; `test_robots_unreachable_fails_closed` (`fetch_robots` returns `None`); `test_robots_disallow_blocks` (`Disallow: /apply`); `test_robots_allow_passes`; `test_actions_refused`; `test_jitter_in_range` (1000 draws within [2, 5]); `test_redirect_off_allowlist_rejected` (`check_final_url`).
- [ ] **Step 2:** Run `uv run pytest tests/unit/apply_helper/test_guards.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement with `urllib.parse.urlsplit(...).hostname` (lowercased) and `urllib.robotparser`. No network code in this module.
- [ ] **Step 4:** Run the same tests. Expected: PASS.

### Task 6: Collector driver and adapter interface

**Files:**
- Create: `src/job_digest/apply_helper/collector.py`, `src/job_digest/apply_helper/collect.py` (module entry), `tests/unit/apply_helper/test_collector.py`
- Modify: `pyproject.toml` (new `[dependency-groups] collect = ["playwright>=1.45"]`; do not add it to `dev`)

**Interfaces:**
- Consumes: everything in Task 5; `CollectedQuestion`, `write_questions` from Task 4.
- Produces:
  - `class SourceAdapter(Protocol)`: `name: str`, `host: str`, `parse(html: str) -> list[CollectedQuestion]` (pure).
  - `ADAPTERS: dict[str, SourceAdapter]` (empty until Task 7).
  - `collect_questions(source: str, url: str, *, fetch_html: Callable[[str], tuple[str, str]], fetch_robots: Callable[[str], str | None], env: Mapping[str, str], out_dir: Path, sleep: Callable[[float], None], rng: random.Random) -> int`: `fetch_html` returns `(final_url, html)`. Order: `refuse_in_actions`, adapter lookup, `host_allowed`, `check_robots`, `sleep(jitter_seconds(rng))`, `fetch_html`, `check_final_url`, `adapter.parse`, `write_questions`; returns the count written. Logs the count only.
  - `playwright_fetch(url: str) -> tuple[str, str]`: imports Playwright lazily inside the function, launches headed Chromium, loads one page, returns `(page.url, page.content())`, closes the browser. Excluded from tests.
  - `collect.py`: `main(argv)` taking `<source> <url>`; wires real fetchers; run as `uv run --group collect python -m job_digest.apply_helper.collect <source> <url>`.

- [ ] **Step 1: Write the failing tests** using a fake adapter registered via a `monkeypatch` of `ADAPTERS`, fake fetchers and `allowed` host patched into the guards: `test_runs_guards_in_order` (a call-log asserts actions refusal first, then robots, then sleep, then fetch); `test_actions_refusal_before_any_fetch` (neither fetcher called); `test_redirect_off_allowlist_writes_nothing` (no file created); `test_robots_failure_writes_nothing`; `test_unknown_source_rejected`; `test_logs_count_only` (`caplog` has no label text).
- [ ] **Step 2:** Run `uv run pytest tests/unit/apply_helper/test_collector.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `collector.py` and `collect.py`. `fetch_robots` default: `httpx.get(origin + "/robots.txt", timeout=10)` with the project's User-Agent, `None` on any error or non-200.
- [ ] **Step 4:** Run the same tests. Expected: PASS.
- [ ] **Step 5:** Run `uv lock` so the new group is recorded. Expected: `uv.lock` updated, no change to default installs.

### Task 7: First source adapter (decision gate)

**Files:**
- Create: `src/job_digest/apply_helper/sources/<source>.py`, `tests/fixtures/apply_helper/<source>.html`, `tests/unit/apply_helper/test_<source>.py`
- Modify: `ALLOWED_HOSTS` in `guards.py`, `ADAPTERS` in `collector.py`, SPEC §14 (record the terms finding)

- [ ] **Step 1: Stop and ask the owner which source comes first.** It is the employer form system behind the owner's digest jobs. Do not guess.
- [ ] **Step 2:** Do the ARCHITECTURE §3.3 check for that source: read its terms and robots.txt, and look for a documented public API for application questions. If terms forbid it, stop and report to the owner. Record the finding in SPEC §14.
- [ ] **Step 3: Write the failing test** `test_parse_fixture` against a sanitized, made-up fixture shaped like that source's real form: asserts the exact labels, field types and `required` flags, and that no value text from prefilled inputs appears.
- [ ] **Step 4:** Run `uv run pytest tests/unit/apply_helper/test_<source>.py -v`. Expected: FAIL.
- [ ] **Step 5:** Implement `parse(html: str) -> list[CollectedQuestion]` with the stdlib `html.parser` or `BeautifulSoup` only if already a dependency; otherwise stdlib. Add the host to `ALLOWED_HOSTS` and the adapter to `ADAPTERS`.
- [ ] **Step 6:** Run the same test. Expected: PASS.
- [ ] **Step 7:** Owner runs the collector once, locally, on one real form; confirm `private/questions/<source>.yaml` holds labels only.

### Task 8: The skill, then final checks

**Files:**
- Create: `.claude/skills/apply-helper/SKILL.md` (needs approval)

- [ ] **Step 1:** Draft SKILL.md: name `apply-helper`, trigger on "help me fill this application"; reads only `private/answers.yaml`; accepts pasted text or a screenshot, never a URL it fetches; for each question returns the matching answer (checking `variants`, then per-profile override), says "no match" otherwise, asks the owner for a new answer and appends an entry with `id`, `question`, `kind`, `answer`, `seen_on`; never submits or fills a page; refuses to run in CI. Show the full text to the owner and get approval before writing the file.
- [ ] **Step 2:** Manual check with the example file copied to a temporary `private/answers.yaml`: paste three neutral sample questions (one reworded, one new) and confirm the match, the "no match" prompt and the appended entry. Remove the temporary file afterwards.
- [ ] **Step 3:** Run the full checks once: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`, `uv run pytest`, `uv run pre-commit run --all-files`. Expected: all pass.

## Self-review

- **Spec coverage:** §5.2 parts (Tasks 2, 3, 6, 8), §5.3 file (3), §5.4 skill (8), §5.5 script and guards (4–7), §5.6 folder guards (2), §9 changes (1, 2, 3). Companion HLD and HOWTO are separate plans and are not in this one.
- **Deviation:** collector location is flagged at the top.
- **Types:** `CollectedQuestion`, `write_questions`, `SourceAdapter`, `ALLOWED_HOSTS` and `ADAPTERS` are named the same everywhere they appear.
