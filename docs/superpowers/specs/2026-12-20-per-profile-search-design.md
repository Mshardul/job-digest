# Per-profile Himalayas search — design

Agreed in conversation on 2026-12-20. Written for: the engineer implementing personalized search.

## Intent

Each profile is a different job search. The shared Himalayas queries `backend engineer`, `tech lead` and `python` filled the store with off-target listings, and two profiles then emailed "no matches" even though 96 jobs had been fetched. Search should use the common engineering queries plus that profile's own roles and strongest skills.

## Goals

- Each evaluated profile has its own Himalayas query list.
- The list is the common queries, plus that profile's role-tier titles, plus two skill-and-role queries.
- Bare skill queries such as `python` are not used.
- A profile's digest only considers jobs whose title matches one of that profile's role tiers.
- Jobs already stored from the old shared search stay in the database; they drop out of a profile when the title misses that profile's roles.

## Non-goals

- No change to Jobicy, RemoteOK or We Work Remotely in this increment.
- No `country=` filter on Himalayas.
- No new profile YAML fields. Queries are derived from existing role tiers and skills.
- No per-profile copy of the jobs table. Jobs stay shared; evaluations stay keyed by profile.

## Approaches considered

1. Role-tier titles only. Tight, but ignores the profile's strongest skills.
2. Role titles and bare skill names. Recreates the noisy `python` search.
3. Common role queries, profile role titles, and the top two skills paired with the top role title. Chosen: personal, and skill searches stay two-word queries, which Himalayas treats more like AND.

## Query list for one profile

Built in this order, then deduplicated case-insensitively, keeping the first spelling:

1. Common queries: `backend engineer`, `tech lead`.
2. Every title in that profile's `role_tiers`, highest points first, and in the order written inside a tier.
3. The two highest-weight skills, ties broken by the order in the profile. Each becomes `"<skill name> <top role title>"`, where the top role title is the first title of the highest-points tier.

Example, using the neutral sample profile: common queries `backend engineer`, `tech lead`; role titles `Tech Lead`, `Staff Engineer`, `Senior Software Engineer`, `Senior SRE`, `Senior Data Engineer`, `Backend Engineer`; skill queries `TypeScript Tech Lead`, `Kotlin Tech Lead`.

`run` builds lists for enabled profiles. `dry-run` builds lists for every profile, or for the `--profile` subset.

## Fetch

- Distinct query strings are fetched once per run, even if two profiles share a query.
- Each query still uses the existing pagination, page cap, known-job stop, 2-second pause and page-batch store.
- A profile's search result is the union of jobs returned by that profile's queries.
- Request volume grows with the number of distinct queries. The 2-second pause stays.

## Evaluation

Evaluation still loads stored jobs from the last 30 days, so a job that passed yesterday can still be selected today. A new gate runs first for that profile: if the job title matches none of the profile's role-tier titles, the job is stored as `excluded` with reason `role`. Title matching is the same whole-word, case-insensitive match used for role fit.

This is what makes the digest personal. Without it, Backend Lead would still be scored against jobs fetched for another profile and against the old `python` listings already in the database.

## Spec and code touch points

- SPEC §3, §4, §6.1, PLAN v0 source/gates, ARCHITECTURE fetch rule, AGENTS.md "fetch once per run".
- Query builder from merged profile data.
- Pipeline: per-profile query lists, distinct-query fetch, role gate.
- Tests with the existing Himalayas fixtures; no live API calls.
