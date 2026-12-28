---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Jobs side panel: stats and "why this score"

## Why

The score breakdown is stored for every job but only readable through `explain`, and verdict counts only through `feedback`. Both belong next to the jobs, to guide tuning.

## Goals

- Selecting a job shows why it got its score.
- With nothing selected, the panel shows application progress and verdict counts.
- The side menu and the panel each collapse and expand.

## Not goals

- Any change to scoring, stored data or the schema. No new migration.
- Removing the `explain` and `feedback` commands.
- Charts.

## Approaches

| Approach | Trade-off |
|---|---|
| Detail opens below the row | Table keeps its width; several jobs can be compared |
| Side panel (picked) | Table stays still and there is room for stats; table is narrower |
| Popup | Quickest glance; covers nearby rows |

## Design

**Panel.** On the right of the Jobs tab only.

**Selecting.** A click on a row selects it and opens the panel if collapsed. Clicks on the job link, verdict buttons, status and note do not select. The score is a button, so the keyboard can select too. A second click, a close button, or filtering the row out returns to the overview.

**Job detail.** Title and company; role tier and points; skills points with each matched skill, where it matched and its factor; other-language penalty; fit; region and pay points; total; profile version and date scored. It is the latest stored score, which can differ from the one at send time. A job with no stored score says so.

**Overview.** It counts the rows the filters show.

- Progress: jobs sent, jobs applied to (those with an "Applied" age), average stored score, and jobs by status. A job sent to two profiles counts once here, except in the average.
- Verdicts: good and bad by score band, role tier and matched skill, with the same bands as `job-digest feedback`. Each profile's verdict counts.

**Collapsing.** Each pane has one button. A collapsed menu keeps a short label per tab, so tabs can still be switched. A collapsed panel is a narrow strip with its button. The browser remembers both across reloads. On a narrow window the panel goes below the table.

**Data.** The rows the page already loads also carry the breakdown, profile version, date scored, role tier and matched skills. The page computes the overview from them.

## Documents to update in the same change

SPEC §13.1 and §13.3; CHANGELOG; PLAN (drop "why this score" and the feedback report).

## Tests

Storage and view tests for the added row fields. Page tests as for the other tabs. Selection, collapsing and the counts are checked in a browser with sample data.

## Left to the builder

Names, exact wording and spacing.
