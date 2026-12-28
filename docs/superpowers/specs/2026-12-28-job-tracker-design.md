---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Job tracker: a local page for sent jobs

## Why

The owner wants to say which emailed jobs were good matches, so scoring can be tuned on their verdicts, and to see where each application stands.

## Goals

- List every job that has been emailed, in one table.
- Mark a job good or bad with one click.
- Set and follow its application status.
- Keep the data in the database, so a later hosted version can use it.

## Not goals

- Buttons in the email, and a hosted server. Both are wanted later and get their own design.
- Interview rounds, contacts, reminders, documents or salary negotiation.
- Jobs that were never emailed, including jobs added by hand.
- Changing scores automatically from verdicts.

## Constraints

- Free, and no new dependency.
- Local only: listens on `127.0.0.1`, refuses to run in GitHub Actions.
- The pipeline reaches the database only through the `Storage` protocol; the tracker does the same.
- Schema changes go through Alembic, with portable SQL.
- Titles, companies, links and verdicts are private: never logged, never committed.

## Approaches

| Approach | Trade-off |
|---|---|
| Separate command with its own page, sharing the server safety code (picked) | Stands alone and can grow into the hosted version; two commands, and a small refactor of the Wingman server |
| A tab in the Wingman page | One window; ties two separate products together and puts the database next to the prepared answers |
| Export a sheet and import it back | Least code; too much friction to keep using |

## Page

`job-digest tracker` prints a link with a per-run token and serves one table, newest first. There is one row for each job sent to each profile.

| Column | Content |
|---|---|
| Sent | Date, in the profile's timezone |
| Profile | Profile name |
| Job | Title linked to the apply page, and company |
| Score | Stored score, `–` if it is no longer stored |
| Verdict | Good, bad or blank |
| Status | One of the statuses below |
| Applied | Days since the status became `applied` |
| Note | Optional short free text |

- Filters: profile, status, verdict.
- A change saves at once, and the row shows that it saved or why it did not.
- Jobs already in sent history appear with status `new` and a blank verdict.

## Verdict and status

The two are independent. A good match can be `skipped` for pay or company without counting against scoring.

- **Verdict** belongs to a profile and a job, because it tunes that profile.
- **Status** and **note** belong to the job, because the owner applies once. A job sent to two profiles shows the same status in both rows.

| Status | Meaning |
|---|---|
| `new` | Emailed, not acted on (default) |
| `saved` | Want to apply |
| `applied` | Application sent |
| `interviewing` | Any round |
| `offer` | Offer received |
| `accepted` | Offer taken |
| `skipped` | Decided not to apply, or the posting closed first |
| `rejected` | They said no |
| `withdrawn` | Pulled out, or declined the offer |

Any status can be set from any other. Each change is kept with its date. There is no "ghosted" status: the days since applying show silence.

## Data

New tables only; existing tables do not change.

| Table | Key | Holds |
|---|---|---|
| `job_status` | `user_id`, `job_id` | Current status, note, updated time |
| `job_status_history` | its own id | `user_id`, `job_id`, status, changed time |
| `job_verdicts` | `user_id`, `profile_id`, `job_id` | Verdict, updated time |

A job with no row is `new`. Times are stored in UTC.

## Safety

- The token, `Host` check, response headers and request size limit used by the Wingman page move into a module both pages share.
- Job text comes from public boards: it is shown as text, never as markup, and only `http(s)` links are clickable.
- Database errors show the error type only.

## Builder's calls

- Port, file layout, page design and error wording.
- How many rows to show at once.

## Order of work

1. Update SPEC (scope, storage, commands), DECISIONS and PLAN. SECURITY changes with the code, as it lists only guards in place.
2. Tables and storage methods.
3. Shared server safety module, after the current Wingman page work is committed.
4. Tracker page: table and verdict.
5. Status, history and note.
6. `job-digest feedback`: for each profile, good and bad counts by score band, role tier and matched skill.
