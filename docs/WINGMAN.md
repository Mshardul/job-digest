---
role: truth
created: 2026-12-23
last_updated: 2026-12-23
note: Source of truth for Wingman. Reasons for decisions are in DECISIONS.md.
---

# Wingman — Specification

Wingman is the owner's application assistant (previously called the apply helper). It is separate from the daily pipeline: it never runs in GitHub Actions, never touches the database, and nothing in SPEC §3 depends on it. It is not part of the digest.

This file follows the same rules as [SPEC.md](SPEC.md): code follows it, and any deviation is agreed first and then written here. Reasons for the decisions are in [DECISIONS.md](DECISIONS.md). Open work is in [PLAN.md](PLAN.md).

## 1. Scope

- A bank of the questions application forms most often ask, each with a prepared answer, in the private folder (§2).
- A Claude skill, `wingman`, that takes a form's questions as pasted text or a screenshot the owner took, returns the matching prepared answers, and adds a new entry when a question has no answer yet.
- A small collector script that gathers the first set of questions from application forms, once per source (§4). It has no source adapter yet.
- A command, `job-digest answer`, that matches pasted questions to the answers file with plain text matching and no model (§5). The skill is an optional extra; the command does not need it.

Not in scope yet: filling forms, logging in, submitting, fetching a page during an application, tailored text per job, tracking applications, and choosing which jobs to apply to. These come later, one at a time, each added here first:

| Step | What | Needs |
|---|---|---|
| 2 | Tailored cover notes and "why us" answers per job | Job text from the digest or review export; `narrative` answers as a base |
| 3 | Tracking applications | A command and a table keyed by `(user_id, profile_id, job_id)`, with a migration |
| 4 | Choosing which jobs to apply to | The existing score and the `verdict` column of `export-review` |
| 5 | Filling forms in the owner's browser; the owner reviews and submits | Its own design added here first, a terms check per host (§4), and the rules in §6 and §7 |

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

A load error names the entry id and never echoes an answer. The file is plain YAML so it stays the contract if Wingman or the humanizer ever moves to its own repository.

## 4. Collector

- Run locally by the owner, headed, for one form URL at a time. It refuses to run when `GITHUB_ACTIONS=true`.
- One adapter per source reads only question labels, field types and whether a field is required. It never fills a field, logs in or clicks submit, and the model has no field for a value.
- Guards, in order: the host is on the allowlist (a host joins it only after the ARCHITECTURE §3.3 terms check, recorded below); the site's robots.txt allows the path, and an unreachable or unparsable robots.txt means refuse; the final URL after navigation is still on the allowlist; 2 to 5 seconds of random jitter before the request. Jitter is etiquette, not permission.
- Himalayas is always denied, even if listed: its terms forbid automated tools and its robots.txt disallows `/apply`. For a Himalayas job the owner opens the link and uses the employer's page.
- Logs carry counts only. Tests use sanitized fixture HTML and make no live requests.

**Terms findings per source**, recorded when each adapter is considered:

- **Himalayas:** denied. Its terms forbid automated tools and its robots.txt disallows `/apply`.
- **We Work Remotely:** no collector adapter. Its robots.txt allows job pages but disallows `/job-seekers/account/`. The "Apply now" button on a listing leads to `/job-seekers/account/register`, an account sign-up page on that disallowed path, and the collector never logs in. No application form is reachable. A keyword scan of the terms page for scraping, crawling and automation found no prohibition, but the page was not read in full.

## 5. Answer command

`job-digest answer [FILE] [--profile ID] [--answers PATH]` reads questions, one per line, from `FILE` or standard input; blank lines are ignored. It answers from the answers file (default `private/answers.yaml`) and never calls a model or any network service. It prints the owner's answers, so it refuses to run when `GITHUB_ACTIONS=true`, like the other commands that print content.

**Matching.** A question and every stored `question` and `variants` wording are normalized: lowercased, punctuation removed, a short list of filler words dropped (such as "do", "you", "your", "the", "please"). The score is the share of words the two have in common (intersection over union), from 0 to 1, taken against the closest wording. `--profile` picks that profile's override from `profiles`, otherwise `answer` is used.

| Outcome | When | Printed |
|---|---|---|
| `MATCH` | Score at least 0.8, the closest entry is not tied with another entry that has a different answer, and the guard below does not apply | The answer, and the stored wording it matched |
| `UNSURE` | Score from 0.5 up to the match line, or a match that the guard or a tie downgraded | The closest wording and its score; no answer |
| `NO MATCH` | Score under 0.5 | Nothing but the question |

**Guard for `choice` entries.** A yes/no question can flip meaning with one word. For a `choice` entry, if the two wordings differ by a negation or requirement word (for example `not`, `no`, `without`, `require`, `sponsorship`, `visa`, `authorized`), the result is `UNSURE` however high the score. The word list and both thresholds are constants in the code, tuned on the owner's real forms.

**Unanswered questions.** Every `UNSURE` and `NO MATCH` question is appended to `unmatched.yaml` next to the answers file, as its wording, its closest entry id and its score, without repeats (compared after normalizing). It never holds an answer. The owner answers these by hand, then adds them to the answers file so the next run matches them.

The command prints a final line with the three counts. Logs carry counts only.

## 6. Form filling (step 5)

Filling needs its own design added here first. Which sites it covers is decided then; no site, LinkedIn included, is committed to here. The rules below hold for any design.

**Where and how it runs**
- Each host passes the ARCHITECTURE §3.3 terms check and the robots.txt check (§4) first. Terms that forbid automation mean no filling on that host.
- On the owner's machine, in a headed browser, one tab, one job at a time. Never in GitHub Actions.
- The owner logs in by hand. Wingman never handles a password, a code or a session token.
- Filling dependencies (Playwright and the like) sit in an optional dependency group, so the digest install and CI do not pull them.

**Submit**
- Wingman never clicks submit. It stops at the final screen; the owner reviews and submits.
- The terminal then records one of `applied`, `skipped`, `pause` or `quit`, and nothing else.

**Blockers (stop and alert)**
- Triggers: a CAPTCHA; a login wall; a 2FA or "unusual activity" page; an unexpected modal, redirect or second tab; a required field with no answer.
- Wingman stops, alerts the owner in the terminal, leaves the page as it is, and waits.
- It never solves, bypasses or retries around a blocker. It continues only when the owner says so.

**Answers**
- **Needs your decision.** Questions about legal consent, EEO or demographic data, background checks and similar are never answered from the file and never typed.
  - This applies to `job-digest answer` and the skill too.
  - Such a question is never `MATCH`. It is shown as `UNSURE` with the note "needs your decision".
  - The word list is a constant in the code, like the `choice` guard in §5.
- **Trust.** An answer may carry an optional `trust` of `high`, `medium` or `low`.
  - Only `high` may be typed without asking.
  - `medium`, `low` and a missing `trust` ask first.
- **Dry run first.** The default run reads the form, matches and writes a report, and types nothing. Typing needs an explicit `--live`.
- **Unknown questions.** Wingman pauses on each one. The owner answers in the browser and presses ENTER in the terminal. The question goes to `unmatched.yaml`.

**Limits and evidence**
- A daily cap on filled applications, set in config.
- Screenshots on error, DOM dumps and match traces (top three candidates, their scores, and the gap between the first two) are written only under `private/`, with a retention period.
- Logs carry counts only (AGENTS rule 7).

**Also kept for the fill design**
- Options-based matching for yes/no questions and dropdowns.
- A pre-submit snapshot cross-check.
- Per-host adapters, built on the existing `SourceAdapter` shape.

**Out of scope, always**
- Solving CAPTCHAs.
- Hiding browser automation flags or spoofing a fingerprint.
- Attaching to the owner's everyday browser profile.

## 7. Humanizer module (step 5)

A separate module, `job_digest.wingman.humanizer`, so it can later move out of Wingman unchanged.

- It is a pure timing policy. It imports no Playwright and nothing from the rest of `job_digest`; a test checks the import boundary. The caller applies the timings.
- It decides: delay per keystroke, characters per burst, thinking pauses, an occasional typo that is backspaced and retyped, delay between fields, and delay between jobs.
- It is seedable. Named profiles `careful`, `normal` and `fast` are versioned (for example `normal@v1`). The profile version and seed are stored with each job's private record, so a run can be replayed.
- Starting values, to be tuned by use: keystroke delay log-normal with a median near 110 ms; bursts of 3 to 10 characters; thinking pauses on about 5% of bursts; typos on 1 to 2% of characters; 0.5 to 1.0 s between fields.
- Its purpose is pacing and a typing rhythm the owner can follow while reviewing. It does not replace the terms check, the robots.txt check, blocker handling or the owner's submit (§6), and it is not used to hide automation. The 2 to 5 second request jitter in §4 is separate and stays in the collector.

## 8. Layout, deferred and rejected

**Layout**

```
src/job_digest/wingman/
    answers.py  matcher.py  questions.py  guards.py  collector.py  collect.py
    humanizer/        (step 5) pure timing policy; imports nothing from job_digest or Playwright
    fill/             (step 5) form filling; uses the humanizer and the guards
tests/unit/wingman/   mirrors the source
```

Wingman stays in this repository for now. It is a subpackage with optional dependency groups, the answers file is plain YAML, and the humanizer has an import boundary (§7), so a split is cheap. A split is considered only if site-specific filling or a larger humanizer is built.

**Deferred (each needs a section here first)**
- **Embedding matching.** Only if `unmatched.yaml` shows real misses of the plain-text matcher. It would sit behind an optional dependency group, use a small local model (never SentenceTransformers, because of its size), and have thresholds tuned on a labelled set of the owner's questions.
- **Dashboard.** A local Streamlit dashboard for editing answers, triaging `unmatched.yaml` and viewing runs. Until then answers are edited in the YAML file.
- **Persistent login profile** for the fill stage.
- **Which sites to fill first**, including LinkedIn Easy Apply (§6).
- **Tailored text, tracking, job choice** (steps 2 to 4 in §1).
- **Comment-safe YAML writes** (`ruamel.yaml`), only if Wingman starts editing the answers file.

**Rejected**
- A GitHub repository as storage for answers, logs or screenshots (AGENTS rule 5).
- Cloud-hosted or headless browsers.
- Queue and state files for applications; step 3 uses the database.
- Mouse-path "stealth", automation-flag hiding and attaching to the real browser profile (§6).
- A command named `submit`; the owner submits in the browser.
- A separate project layout, `structlog`, `rich` and older Python versions.
- Embedding-index rebuilds in Actions, and a 0.75 match threshold (ours are 0.8 and 0.5).
