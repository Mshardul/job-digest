---
role: plan
status: open
created: 2026-12-29
last_updated: 2026-12-29
---

# Mark duplicate jobs — design

## Why

The same job is stored several times: one posting per country, a repost, or a copy on another source. The digest skips only copies from different sources, so one role can take several places in an email. In a 30-day report of 2,856 listings there were 87 same-source groups and 11 cross-source ones.

## Goals

- Record in the database which listings are one job.
- Send at most one copy of a job to a profile, ever, within the window below.
- Never lose a job because the copy kept as original is closed to the owner.

Not goals: showing "also on" in the email, merging fields into one richest copy, matching near titles or company variants, correcting marks by hand, and changing the `dupes` report.

## Constraints

No new dependency or setting. Database code stays portable. The schema change goes through Alembic, and must be on `main` before any local command that migrates touches the real database.

## Approaches

- **A stored `duplicate_of` column with the send rule (chosen):** one definition of "same job" for the digest and later features; needs a migration.
- Match in memory when sending, column later: no migration now, but the rule is built twice.

## Design

**Column.** `jobs.duplicate_of`, nullable, referring to `jobs.id`. Empty means the listing is an original. A copy points at its original, never at another copy. Nothing is deleted.

**Same job.** Company and cleaned title both equal, as today, from any source, and posted within the maximum job age (30 days) of the original. A listing further apart starts a new original. A listing with no company or title is never a copy.

**Original.** The listing seen first; ties go to the lower id.

**Marking.** On each run, after any fetch and before sending, marks are worked out again for all stored jobs. The result for older rows does not change when newer rows arrive, existing rows are covered by the first run, and a changed rule needs no special command. Only changed marks are written. It reads the matching fields, not descriptions.

**Sending.** For each profile, a job and its copies are one group:

1. Copies that fail the profile's gates or `min_fit` are ignored.
2. If any copy in the group was already sent to the profile, nothing from the group is sent.
3. Otherwise one copy is sent, chosen as today: Himalayas first, then posted within `recent_days`, then higher score, then newer date.

The window in marking is measured from the original, so a repost can be marked as a new job while a copy of it was sent days ago. Sending therefore also skips a listing with the same company and title as one sent to the profile within the maximum job age, and one email never holds the same company and title twice.

This replaces the cross-source skip. Which copy is the original does not affect which copy is sent. Logs carry counts only.

**Documents.** SPEC §5.4 describes this rule, DECISIONS records it, and PLAN drops the items it completes, in the same change as the code.

## Cost of being wrong

Two different openings with the same title at one company, posted within 30 days, are treated as one, and only one is sent.
