# Wingman — direction after v1

- **Status:** decisions approved by the owner on 2026-12-23.
- **Where the rules are:** SPEC §14. This file holds the reasons. SPEC, ARCHITECTURE, SECURITY and PLAN win over it.
- **Name:** Wingman is the new name of the apply helper. The v1 design, [2026-12-22-apply-helper-design.md](2026-12-22-apply-helper-design.md), stays as the record of v1.

## 1. Where Wingman is going

```mermaid
flowchart LR
    v1["v1 (building)<br/>answers bank, matcher,<br/>skill, collector"]
    p2["Next small steps<br/>needs-your-decision guard,<br/>trust field, unmatched triage"]
    s234["Steps 2 to 4<br/>tailored text, tracking,<br/>job choice"]
    fill["Step 5<br/>fill forms, owner submits<br/>(humanizer module)"]
    later["Deferred<br/>embeddings, dashboard,<br/>login profile"]

    v1 --> p2 --> s234
    p2 --> fill
    fill -.-> later
    s234 -.-> later
```

## 2. Approaches considered

| | A. Answers only (v1) | B. Fill LinkedIn Easy Apply | C. Fill employer ATS forms |
|---|---|---|---|
| Does | Returns prepared answers; the owner types them | Fills the form in the owner's logged-in browser, stops at submit | Fills the form, stops before submit |
| Matching | Token overlap, no model | Exact, fuzzy and embeddings | Embeddings |
| Safety | Allowlist, robots.txt, Actions refusal, fixtures | Logs, screenshots, tests; no terms or robots check | Little |

- B and C are what the repo had parked as "browser form filling with the owner clicking submit".
- They are the direction after v1, under the rules in SPEC §14.6 and §14.7.

## 3. Decisions and reasons

| # | Decision | Why |
|---|---|---|
| 1 | v1 returns answers. Filling forms is a later increment. | Retyping is the biggest pain; answers alone fix it with no terms risk. |
| 2 | Name is Wingman. Stays in this repository for now. | The bank, matcher, guards and spec are already here. A split is cheap later (§5). |
| 3 | A humanizer is wanted, as its own module. | It must be able to leave Wingman later. |
| 4 | Keep the plain-text matcher. Embeddings only if `unmatched.yaml` shows misses, behind an optional group. | No measured miss rate yet; embedding scores need calibration; heavy models cost install size. |
| 5 | No dashboard now. Streamlit later. | Edit the YAML by hand for now; no web dependency; answers stay out of a running server. |
| 6 | Rename everything to Wingman now. | Few things use the old name today, so it is cheapest now. |
| 7 | Sites to fill are decided at the fill design. Every host needs the terms and robots check first. | Depends on what the collector finds on the forms behind the digest jobs. |
| 8 | The humanizer is a subpackage with no imports from the rest of the app, enforced by a test. | Most of the independence with no packaging overhead. |
| 9 | The humanizer does pacing and typing rhythm only. On a CAPTCHA, check or other hindrance, Wingman detects it, alerts the owner and waits. | Terms check, robots check, no CAPTCHA solving and owner-submits stay mandatory. |
| 10 | Both this design doc and SPEC/PLAN edits. | SPEC holds the rules; this file keeps the reasoning. |
| 11 | The keep, defer and discard list in §4 is approved. | |
| 12 | Docs and rename done now, on top of the uncommitted v1 work. | One change, reviewed together. |

## 4. Ideas for the fill stage

### Kept now (SPEC §14.6, §14.7)
- Never answer legal, EEO, consent or background-check questions from the file.
- Detect blockers (CAPTCHA, login wall, 2FA, unknown field, unexpected modal) and hand over to the owner.
- The owner clicks submit. The terminal records `applied`, `skipped`, `pause` or `quit` only.
- Single tab, one job at a time, headed, local.
- A seedable humanizer with versioned `careful`, `normal` and `fast` profiles.

### Kept for the fill stage (not built)
- `trust` field on answers.
- Dry run by default, with a report.
- Pause on each unknown question and wait for ENTER.
- Match traces (top three, scores, gap), stored under `private/` only.
- Options-based matching for yes/no and dropdowns.
- Daily cap.
- Screenshots and DOM dumps on error.
- Pre-submit snapshot cross-check.
- Per-host adapters (already `SourceAdapter`).

### Deferred (SPEC §14.8)
- Embeddings, dashboard, persistent login profile.
- LinkedIn Easy Apply and other fill targets.
- Cover letters and CV parsing (step 2), tracking (step 3).
- Comment-safe YAML writes.

### Rejected (SPEC §14.8)
- GitHub repo as storage for answers, logs and screenshots.
- Cloud and headless browsers.
- Queue and state files; step 3 uses the database.
- Mouse-path "stealth", automation-flag hiding, attaching to the real browser profile.
- A `submit` command.
- A separate project layout, `structlog`, `rich`, older Python versions.
- Embedding-index rebuilds in Actions; a 0.75 match threshold (ours are 0.8 and 0.5).

## 5. Layout and splitting

```
src/job_digest/wingman/
    answers.py  matcher.py  questions.py  guards.py  collector.py  collect.py   (v1, exist)
    humanizer/        (step 5) pure timing policy; imports nothing from job_digest or Playwright
    fill/             (step 5) form filling; uses the humanizer and the guards
tests/unit/wingman/   mirrors the source
```

- **What keeps a split cheap:** optional dependency groups, the answers file as plain YAML, and the humanizer import boundary.
- **When to split:** only if site-specific filling or a larger humanizer is built.
- **Why plain YAML:** it is the contract if Wingman or the humanizer ever moves to its own repository.

## 6. Open for the owner

- Which hosts Wingman fills first, decided at the fill design.
- The word list for "needs your decision" questions, and the `trust` default; both tuned on real forms.
- Retention period for screenshots and traces under `private/`.

## 7. Next increments

1. "Needs your decision" guard in the matcher and the skill (small, v1 scope).
2. Optional `trust` field in the answers model.
3. Triage command for `unmatched.yaml`.
4. First collector adapter, once a source passes the terms check.
5. Fill design (SPEC §14.6), then the humanizer module, then filling.
