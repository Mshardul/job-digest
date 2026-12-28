---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Per-query Himalayas stats — design

## Why

A daily run makes about 70 Himalayas requests and many queries return the same jobs. Run records count only totals per source, so no query can be dropped with evidence. The owner also expects to need more logging later.

## Scope

- Save what each Himalayas query did in every fetch run.
- A read-only command that reports it over the last runs.
- Fix the funnel's `new` count, which counts a job once per query that returns it (seen on an empty database: `fetched 1890`, `new 3763`).
- Read "Anywhere in the World", "Anywhere, USA" and "India (Remote)" as intended in Jobicy and RemoteOK locations: a worldwide word means no restriction, and a bracketed "Remote" is ignored. A plain "Remote" next to a place does not lift the restriction.
- Only a failed Himalayas fetch makes the next run fetch Himalayas up to the page cap. A failed source without paging does not.

Not in scope: removing or changing any query, per-query stats for other sources, calibration.

## Approaches

- One-off local report: an answer at once, but about 70 extra live calls and one day's snapshot.
- **Save per-query stats each run (chosen):** evidence over many days with no extra calls, and it stays useful as profiles change. The cost is waiting about a week before cutting.
- Cut by judgement: immediate, but jobs can be lost without knowing.

## Design

**Saved per run**, inside the Himalayas entry of the run's source stats (no schema change), keyed by query string:

- requests made, including retries
- ids of all jobs returned
- whether the query failed

**Command** `job-digest queries [--runs N]` (default 7). One line per query, summed over those runs:

`requests, returned, only here, good, drop`

- `drop` marks a set of queries that can all be removed together without losing a good job from any profile that searches them.

- "Good" means some profile's stored evaluation of the job passed the gates with `fit` at or above that profile's `min_fit`.
- Lines are sorted by `drop`, then "good", then "only here", so candidates for removal come first.
- A query that ran in fewer than N runs shows its run count.
- Runs saved before this change are skipped.

Local only: it refuses to run inside GitHub Actions, because query strings come from profile titles and skills. Logs gain counts only, never query strings.

**The `new` count** is the number of different jobs, by source and source job id, that were stored in this run and were not stored before it.

**Docs, same change:** SPEC §10.5 and §12. PLAN: an item to cut queries after a week of data, and one for richer run records and logs as needs come up.

**Tests:** recorded fixtures for the counts, "only here" across overlapping queries, a failed query, the report's order, `new` with repeated results, and the Actions refusal.

## Left to the builder

- Exact JSON shape, leaving room for more per-query numbers later.
- How the report looks up evaluations by source job id.
