---
role: truth
created: 2026-12-23
last_updated: 2026-12-29
note: Source of truth for Wingman. Reasons for decisions are in DECISIONS.md.
---

# Wingman — Specification

Wingman is the owner's application assistant (previously called the apply helper). It is separate from the daily pipeline: it never runs in GitHub Actions, and nothing in SPEC §3 depends on it. Only the fill command writes to the database (§6); the answers, collector, matcher and humanizer never do. It is not part of the digest.

This file follows the same rules as [SPEC.md](SPEC.md): code follows it, and any deviation is agreed first and then written here. Reasons for the decisions are in [DECISIONS.md](DECISIONS.md). Open work is in [PLAN.md](PLAN.md).

## 1. Scope

- A bank of the questions application forms most often ask, each with a prepared answer, in the private folder (§2).
- A Claude skill, `wingman`, that takes a form's questions as pasted text or a screenshot the owner took, returns the matching prepared answers, and adds a new entry when a question has no answer yet.
- A small collector script that gathers the first set of questions from application forms, once per source (§4). It has no source adapter yet.
- Three tabs of the local app, `job-digest web` (§5.1), that turns a form into questions with prepared answers to copy, and collects match feedback and new questions.
- A command, `job-digest answer`, that matches pasted questions to the answers file with plain text matching and no model (§5). The skill is an optional extra; the command does not need it.

Not in scope yet: filling forms, logging in, submitting, fetching a page during an application (other than reading the questions behind a link pasted into the web page), tailored text per job, tracking applications, and choosing which jobs to apply to. These come later, one at a time, each added here first:

| Step | What | Needs |
|---|---|---|
| 2 | Tailored cover notes and "why us" answers per job | Job text from the digest or review export; `narrative` answers as a base |
| 3 | Tracking applications | A command and a table keyed by `(user_id, profile_id, job_id)`, with a migration |
| 4 | Choosing which jobs to apply to | The existing score and the `verdict` column of `export-review` |
| 5 | Filling forms in the owner's browser; the owner reviews and submits | A terms check per host (§4), and the rules in §6 and §7 |

Nothing is ever submitted without the owner's review.

## 2. Private folder

`private/` holds the answers file, the collected questions (`private/questions/<source>.yaml`), the CV and later the tracking file. It is gitignored and blocked by the pre-commit hook (SECURITY.md §2.1). `private.example/` holds a neutral example. When the owner runs the skill, the answers enter the Claude session; the repository, logs and CI never see them.

## 3. Answers file

`private/answers.yaml` is plain YAML with a list of entries:

| Field | Meaning |
|---|---|
| `id` | Stable key, pattern `^[a-z][a-z0-9-]*$`, unique |
| `question` | Canonical wording |
| `variants` | Other wordings seen on real forms |
| `kind` | `fact`, `choice` or `narrative` (one base answer for now) |
| `answer` | The prepared answer; not blank |
| `profiles` | Optional answers per profile id that replace `answer` for that profile |
| `seen_on` | Sources where the question appeared |
| `trust` | Optional: `high`, `medium` or `low`; only `high` is typed without asking; missing, `medium` or `low` asks first |

A load error names the entry id and never echoes an answer. The web page writes this file only on an explicit Save or Approve: comments and layout are kept, the previous file is kept as `answers.yaml.bak`, and a result that would not load, would not read back as typed, or would change a second entry through a shared anchor is not written. The file is plain YAML so it stays the contract if Wingman or the humanizer ever moves to its own repository.

## 4. Collector

- Run locally by the owner, headed, for one form URL at a time. It refuses to run when `GITHUB_ACTIONS=true`.
- One adapter per source reads only question labels, field types and whether a field is required. It never fills a field, logs in or clicks submit, and the model has no field for a value.
- Guards, in order: the host is on the allowlist (a host joins it only after the ARCHITECTURE §3.3 terms check, recorded below); the site's robots.txt allows the path, and an unreachable or unparsable robots.txt means refuse; the final URL after navigation is still on the allowlist; 2 to 5 seconds of random jitter before the request. Jitter is etiquette, not permission.
- Himalayas is always denied, even if listed: its terms forbid automated tools and its robots.txt disallows `/apply`. For a Himalayas job the owner opens the link and uses the employer's page.
- Logs carry counts only. Tests use sanitized fixture HTML and make no live requests.

**Terms findings per source**, recorded when each adapter is considered:

- **Himalayas:** denied. Its terms forbid automated tools and its robots.txt disallows `/apply`.
- **We Work Remotely:** no collector adapter. Its robots.txt allows job pages but disallows `/job-seekers/account/`. The "Apply now" button on a listing leads to `/job-seekers/account/register`, an account sign-up page on that disallowed path, and the collector never logs in. No application form is reachable. A keyword scan of the terms page for scraping, crawling and automation found no prohibition, but the page was not read in full.
- **Greenhouse:** questions come from the public Job Board API, `GET boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}?questions=true`, with no login. Its robots.txt disallows only `/embed/`. The API docs describe it for building careers pages and state no restriction on others reading it. MyGreenhouse accounts are never used; their user agreement bans automated access.

## 5. Answer command

`job-digest answer [FILE] [--profile ID] [--answers PATH]` reads questions, one per line, from `FILE` or standard input; blank lines are ignored. It answers from the answers file (default `private/answers.yaml`) and never calls a model or any network service. It prints the owner's answers, so it refuses to run when `GITHUB_ACTIONS=true`, like the other commands that print content.

**Matching.** A question and every stored `question` and `variants` wording are normalized: lowercased, punctuation removed, a short list of filler words dropped (such as "do", "you", "your", "the", "please"). The score is the share of words the two have in common (intersection over union), from 0 to 1, taken against the closest wording. `--profile` picks that profile's override from `profiles`, otherwise `answer` is used.

| Outcome | When | Printed |
|---|---|---|
| `MATCH` | Score at least 0.8, and the closest entry is not tied with another entry that has a different answer | The answer, and the stored wording it matched |
| `UNSURE` | Score from 0.5 up to the match line, or a match that a tie downgraded | The closest wording and its score; no answer |
| `NO MATCH` | Score under 0.5 | Nothing but the question |

**Unanswered questions.** Every `UNSURE` and `NO MATCH` question is appended to `unmatched.yaml` next to the answers file, as its wording, its closest entry id and its score, without repeats (compared after normalizing). It never holds an answer. The owner answers these by hand, then adds them to the answers file so the next run matches them.

The command prints a final line with the three counts. Logs carry counts only.

## 5.1 Web tabs

`job-digest web [--port 8765] [--answers PATH]` serves the local app (SPEC §13.1) on the owner's machine; the Answer form, Match feedback and New questions tabs are Wingman's. It prints the answers, so it refuses to run when `GITHUB_ACTIONS=true`. The Wingman code has no database access.

**Input.** One box, three kinds of input, detected automatically.

| Input | How it is read |
|---|---|
| Questions as text | One per line, as `answer` reads them |
| HTML copied from the developer tools | Parsed locally for labels, field types, required flags and options. Nothing is fetched. Options of custom dropdowns may be missing until opened, and a form inside an iframe must be copied from inside the frame |
| Form link | Questions are read from a supported platform (§4). Greenhouse only |

The parser never keeps a field's value. Pasted HTML is never rendered or run.

**Answer form tab.** A profile picker, a **Find answers** button and one table row per question: its number in form order, the question, the match, the start of the answer and a Copy button. The panel shows the selected question: the closest stored wording, the match pill, the options with the matched one highlighted, and an editable answer box with Copy, Save and Undo. A score below the match line still shows the closest answer, marked as unsure.

- **Saving a match** (50 and up) writes the entry's default answer, or only the chosen profile's, and can remember the question's wording. A row whose answer came from a profile starts on that profile.
- **Saving under 50**, or with no words in common, never overwrites the closest entry: it adds a new entry with a name and a kind, after a preview.
- **✓ and ✗** appear on an inexact match. ✓ adds the wording to the entry, after a preview; ✗ rejects it.
- Edits not saved are marked. Finding answers again asks before replacing them, and so does closing the page.

**Review list.** Every inexact question goes to `private/review/questions.yaml` with its wording, closest entry id, score, state (undecided, approved or rejected) and where it was seen; never an answer. Questions in `unmatched.yaml` are added to it. An undecided question that now matches exactly is not shown. A list that cannot be read is named in an error and left as it is; answers can still be found and saved. The older `accepted.yaml` and `rejected.yaml` are read once to build it; accepted pairs start as undecided, since they were never written to the answers file.

**Match feedback tab.** Close matches, 50 to 99, filtered by state. The panel shows the chosen entry's stored question; the entry can be changed while undecided, from a list searchable by name or question. **Approve** previews the entries and adds the wordings; **Reject** keeps the pair out. Both work on ticked rows too. A rejected pair can return to undecided or become a new question.

**New questions tab.** Matches under 50, filtered by state. The panel saves a new entry (name, question, answer, kind, other wordings, profile answers, trust, seen on) or adds the question as a wording of an existing entry, after a preview, or discards it. A question reworded before saving keeps the form's wording as a variant. Ticked questions can be discarded together.

**Safety.** The server listens on `127.0.0.1` only, checks the `Host` header and requires a token made for that run. Logs carry counts only.

## 6. Form filling (step 5)

No host adapter exists and filling is not being built now. The fill core knows nothing about a site. Each host is an adapter (§4 shape) that reads the form and acts on it. Hosts are added one at a time, each after its terms check; none is committed here.

**Where and how it runs**
- Each host passes the ARCHITECTURE §3.3 terms check and the robots.txt check (§4) first. Terms that forbid automation mean no filling on that host.
- On the owner's machine, in a headed browser, one tab, one job at a time. Never in GitHub Actions; the command refuses when `GITHUB_ACTIONS=true`.
- Filling dependencies (Playwright and the like) sit in an optional dependency group, so the digest install and CI do not pull them.

**Command**
- `job-digest fill JOB [JOB ...] [--live] [--answers PATH]` fills the application form of each stored job, in order, in one run and one browser session. `JOB` is a job id or its exact listing or apply URL, as for `explain` (SPEC §12). It is a dry run unless `--live` is given. A job that is not stored is an error.
- Settings live in `private/wingman.yaml`: `profile` (required: the digest profile whose answers and `user_id` are used) and `humanizer` (`careful`, `normal` or `fast`; `normal` when missing). A missing file, a missing `profile` or an unknown value is a load error that names the key.
- The database comes from `WINGMAN_DATABASE_URL`, a key of its own. It holds the same value as `DATABASE_URL` for now and is never read from GitHub Actions. A missing value is an error that tells the owner which variable to set.

**Login**
- The owner logs in by hand. Wingman never handles a password, a code or a session token.
- A run uses a fresh browser profile and keeps it until the run ends. One login per host serves every later job on that host in the same run. Nothing is saved to disk when the run ends, so the next run logs in again.
- Wingman detects when a page needs a login: the first visit to a host, or a session that has expired. It alerts the owner in the terminal, leaves the page as it is, and waits. After the owner logs in and says so, it continues in the same session.

**Submit**
- Wingman never clicks submit. It stops at the final screen; the owner reviews and submits.
- The terminal then asks for one of `applied`, `skipped`, `pause` or `quit`, and records it (see Records).

**Blockers (stop and alert)**
- Triggers: a CAPTCHA; a login wall (the login case above); a 2FA or "unusual activity" page; an unexpected modal, redirect or second tab; a required field with no answer; a pre-submit mismatch (see Answers).
- Wingman stops, alerts the owner in the terminal, leaves the page as it is, and waits.
- It never solves, bypasses or retries around a blocker. It continues only when the owner says so.

**Answers**
- **Trust.** See `trust` in §3.
- **Dry run first.** The default run reads the form, matches and writes a report, and types nothing. Typing needs an explicit `--live`.
- **Unknown questions.** On `UNSURE` and `NO MATCH` Wingman pauses on the question. The owner answers in the browser and presses ENTER in the terminal. The question goes to `unmatched.yaml`.
- **Options.** For a yes/no, radio or dropdown field, the stored answer is matched against each option label with the matcher of §5. Wingman picks an option only when exactly one scores `MATCH` and none ties with another; otherwise the field is `UNSURE` and Wingman pauses. There is no negation check: the owner reviews every form (§5 and DECISIONS).
- **Pre-submit cross-check.** On the final screen Wingman reads back every field it filled and compares the page's value to the planned answer (the chosen option label for option fields). Any difference is a blocker that names the field label in the terminal.

**Records**
- **Dry-run report.** `private/fill-reports/<job_id>.yaml`, one per job. Per field: label, required flag, outcome (`MATCH`, `UNSURE` or `NO MATCH`), matched entry id, score and planned answer. A job is identified by its `job_id` only; no title or company.
- **Fill attempts.** One database row per job per run, live or dry, written when the job ends and migrated with Alembic. It holds `user_id`, `profile_id`, `job_id`, a run id (the UTC start time of the run), the host, whether the run was live, the outcome, start and end times (UTC), the humanizer profile and `seed` (live runs), the number of fields by outcome (`MATCH`, `UNSURE`, `NO MATCH`) and the blocker kinds hit. It never holds an answer, a field label or any form text. If the write fails, Wingman tells the owner and starts no further job. It is a log, not a queue.
- **Statistics.** `job-digest fill-stats` prints the counts of attempts and outcomes per host and per company, the company taken from the stored job. There is no daily limit; the counts are for the owner to watch. The company join needs the jobs table in the same database as `WINGMAN_DATABASE_URL`.
- **Evidence.** Screenshots on error, DOM dumps and match traces (top three candidates, their scores, and the gap between the first two) go only under `private/fill-evidence/<run_id>/`. Files older than 30 days are deleted at the start of each fill run. Reports are not deleted.
- Logs carry counts only (AGENTS rule 7).

**Out of scope, always**
- Solving CAPTCHAs.
- Hiding browser automation flags or spoofing a fingerprint.
- Attaching to the owner's everyday browser profile.

## 7. Humanizer module (step 5)

A separate module, `job_digest.wingman.humanizer`, so it can later move out of Wingman unchanged.

- It is a pure timing policy. It imports no Playwright and nothing from the rest of `job_digest`; a test checks the import boundary. The caller applies the timings.
- It decides: delay per keystroke, characters per burst, thinking pauses, an occasional typo that is backspaced and retyped, delay between fields, and delay between jobs.
- It is seedable. Named profiles `careful`, `normal` and `fast` are versioned (for example `normal@v1`). The profile version and seed are stored with each fill attempt (§6), so a run can be replayed. Each call takes a key (the field label, or the job id for the job delay) and draws from its own generator derived from the seed and key, so any field replays alone and call order does not matter.
- Defaults for `normal@v1`, to be tuned by use: keystroke delay log-normal with median 110 ms and sigma 0.35; bursts of 3 to 10 characters; thinking pauses of 0.4 to 1.2 s on 5% of bursts; typos on 1.5% of ASCII QWERTY letters (backspaced and retyped; characters outside the map are never mistyped); 0.5 to 1.0 s between fields; 20 to 60 s between jobs. `careful@v1` scales every delay by 1.5× and `fast@v1` by 0.6×; sigma, rates and burst bounds stay unchanged.
- Its purpose is pacing and a typing rhythm the owner can follow while reviewing. It does not replace the terms check, the robots.txt check, blocker handling or the owner's submit (§6), and it is not used to hide automation. The 2 to 5 second request jitter in §4 is separate and stays in the collector.

## 8. Layout, deferred and rejected

**Layout**

```
src/job_digest/wingman/
    answers.py  matcher.py  questions.py  guards.py  collector.py  collect.py
    writer.py         the only writer of the answers file
    web/              the web tabs' API (§5.1); the page is in job_digest/web/
    humanizer/        (step 5) pure timing policy; imports nothing from job_digest or Playwright
    fill/             (step 5) form filling; uses the humanizer and the guards
        session.py  blockers.py  options.py  config.py  report.py  evidence.py  store.py  stats.py  runner.py
        hosts/        one adapter per host
tests/unit/wingman/   mirrors the source
```

Wingman stays in this repository for now. It is a subpackage with optional dependency groups, the answers file is plain YAML, and the humanizer has an import boundary (§7), so a split is cheap. A split is considered only if site-specific filling or a larger humanizer is built.

**Deferred (each needs a section here first)**
- **Embedding matching.** Only if `unmatched.yaml` shows real misses of the plain-text matcher. It would sit behind an optional dependency group, use a small local model (never SentenceTransformers, because of its size), and have thresholds tuned on a labelled set of the owner's questions.
- **Login kept across runs** for the fill stage; today a login lasts one run (§6).
- **Tailored text, tracking, job choice** (steps 2 to 4 in §1).

**Rejected**
- A GitHub repository as storage for answers, logs or screenshots (AGENTS rule 5).
- Cloud-hosted or headless browsers.
- Queue and state files for applications; step 3 uses the database. The fill attempts table (§6) is a log, not a queue.
- Mouse-path "stealth", automation-flag hiding and attaching to the real browser profile (§6).
- A command named `submit`; the owner submits in the browser.
- A separate project layout, `structlog`, `rich` and older Python versions.
- Embedding-index rebuilds in Actions, and a 0.75 match threshold (ours are 0.8 and 0.5).
