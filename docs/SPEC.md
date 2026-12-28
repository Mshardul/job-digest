---
role: truth
created: 2026-11-16
last_updated: 2026-12-29
note: Source of truth. Every decision goes through this file first.
---

# Job Digest — Product Specification

This document defines what Job Digest does. It is the source of truth for implementation: every decision goes through this spec first, and code follows it. If code contradicts the spec, the code is wrong; report it. Any deviation is agreed first and then written here.

Related documents:
- [ARCHITECTURE.md](ARCHITECTURE.md) — how the code is structured, configured and deployed
- [SECURITY.md](SECURITY.md) — privacy and security guards
- [PLAN.md](PLAN.md) — open work and the backlog
- [DECISIONS.md](DECISIONS.md) — why decisions were made
- [WINGMAN.md](WINGMAN.md) — the application assistant, separate from the digest
- [BENCHMARKS.md](BENCHMARKS.md) — measured database size over time

---

## 1. Purpose

Job Digest fetches remote job listings from public job boards, filters them against one or more personal profiles, scores what is left, and emails a short daily list of the best matches for each profile. Every job in the email links straight to its apply page.

The goal is a list short enough to read over coffee: at most ten jobs per profile per day, never a job that profile has already been sent, and nothing that the reader cannot actually apply to.

## 2. Scope

### 2.1 In scope for v1

- Remote jobs only, and only jobs open to the profile's eligible regions (or whose eligibility cannot be determined; see §6.2).
- One user: whoever runs the repository. That user may keep several profiles (for example a backend-lead search and an engineering-manager search). The data model carries a `user_id` from day one so more users can be added without a schema rewrite, and a `profile_id` so each search is scored and sent on its own.
- Four public sources: Himalayas, Jobicy, RemoteOK and We Work Remotely (§4).
- One compact daily email per enabled profile, sent in the morning of the profile's timezone, all to the same recipient (`NOTIFY_TO`).
- Every fetched job is stored, and every profile's status and score for that job are stored, so past decisions can be inspected.
- A local job tracker for the jobs that were emailed (§13).
- Zero cost: every component runs on a free tier.

### 2.2 Out of scope for v1

- Scraping LinkedIn, Naukri, Indeed or any site that forbids it.
- Company career pages and ATS boards (Greenhouse, Lever, Ashby).
- LLM-based checks of any kind.
- Filtering by timezone overlap (the field is stored, not used).
- Pay-based scoring and currency conversion.
- A UI for creating or editing profiles. Profiles are edited in YAML.
- Flagging a job that appears under several of a user's profiles, or showing which profiles overlap most.
- Outreach help (finding contacts, drafting cold emails). Planned as a separate project; see PLAN.md.

Wingman ([WINGMAN.md](WINGMAN.md)) is separate from the daily pipeline and is not part of the digest.

These are tracked in the backlog in [PLAN.md](PLAN.md).

### 2.3 Audience over time

1. **v1:** a single user (you), with one or more profiles.
2. **Next:** a few friends, each receiving their own separate email.
3. **Long term:** a configurable newsletter where each person sets their own domain, skills, roles and weights.

Until the newsletter exists, anyone else can run Job Digest by forking the repository and supplying their own credentials and profile (see the README and HOWTO.md).

### 2.4 Profiles

One `profile.yaml` (and one `JOB_DIGEST_PROFILE` secret) holds shared settings plus a `profiles:` list. A single search is a list of one. The flat single-profile file shape is not accepted.

Shared fields, written once: `user_id`, `timezone`, `eligible_regions`, `primary_languages`, `exclude`, and optionally `min_fit` and `scoring`.

Each profile entry has:

| Field | Meaning |
|---|---|
| `id` | Database key. Pattern `^[a-z][a-z0-9-]*$`, unique in the file (case differences included). |
| `name` | Email subject tag. Non-blank. |
| `profile_version` | Integer ≥ 1. Bumped when that profile's weights or thresholds change. |
| `enabled` | Optional, default `true`. `run` sends only enabled profiles. |
| `role_tiers`, `skills` | Required. The search's own roles and weighted skills. |
| `skills_saturation`, `min_fit`, `scoring` | Optional overrides of the shared values. |
| `exclude` | Optional. Added to the shared exclusion lists. |

Merge rules:

- A profile inherits every shared field.
- `exclude.roles`, `exclude.levels` and `exclude.title_languages` are the shared list followed by the profile's list, without duplicates. Merging never mutates the shared lists.
- A profile's `min_fit`, `scoring` and `skills_saturation` replace the shared value when present.
- After merging, `min_fit` must exist. If neither the shared level nor the profile sets it, that is an error naming the profile.
- The loader returns one merged profile per entry, with `id`, `name` and `enabled` added.

`validate-profile` checks every profile. It warns, per profile, when `min_fit` is low enough that skills alone could qualify (§7), and it warns when no profile is enabled. In GitHub Actions it prints only `Profile is valid.` or `Profile is invalid.` plus warning and error counts, with no profile ids or other profile detail.

## 3. Daily pipeline

Each run performs these steps in order:

1. **Validate** every profile and the required environment variables; stop with a clear message if anything is missing or malformed.
2. **Migrate** the database to the latest schema (fails loudly on error).
3. **Fetch** listings from every enabled source (§4). Himalayas queries are built per evaluated profile; each distinct query is fetched once. Each page is stored as soon as it arrives (§10.1).
4. **Normalize** each listing into the common job shape (§5).
5. **Deduplicate** (§5.4).
6. **Close jobs** that disappeared from sources that return a complete feed (§5.5).
7. **For each enabled profile:** gate, score, select, render and send (§6–§9). Failures are stored as `excluded` with a reason. One profile erroring, or one source failing, does not stop the other profiles' emails. The run still exits non-zero so GitHub flags it.
8. **Record** sent history, job statuses, score breakdowns and the run summary with its funnel (§10). Sent history is written only after a successful send, so a failed send is retried on the next run. History is written immediately after SMTP accepts the mail. A job whose stored evaluation status is `sent` is also treated as already sent.
9. **Alert** the operator if a health check failed (§11).

`dry-run` fetches, then evaluates every profile unless `--profile <id>` is given, and prints each rendered email without sending. `preview` and `send` skip the fetch and use jobs already stored.

## 4. Sources

Four sources are used. Remotive is not used: its public feed is small, delayed by 24 hours and ignores its own filters. The queries below are defaults; a fork replaces them in settings.

| Source | Endpoint style | Queries (configurable) | Requests/day |
|---|---|---|---|
| **Himalayas** (primary) | JSON search API: `/jobs/api/search` with `q`, `sort=recent`, `page`; 20 jobs per page | Per profile: common queries `backend engineer`, `tech lead`, plus that profile's role-tier titles, plus two `"<skill> <top role title>"` queries (§4.0) | grows with distinct queries |
| **Jobicy** | JSON API: `/api/jobs`; up to 100 jobs per call | `industry=engineering` with `geo=apac`, `geo=anywhere` and `geo=india`; no keyword | 3 |
| **RemoteOK** | JSON API filtered by tags; 13–24 jobs per tag in a trial | `tags=python`, `tags=golang`, `tags=backend` | 3 |
| **We Work Remotely** | RSS per category; no search | Back-End, DevOps, Programming and All Other feeds | 4 |

Himalayas request count grows with the number of distinct per-profile queries and pages. The other sources stay at a handful of requests a day.

We Work Remotely has no search, so every job from its four feeds is a candidate for every profile; the role gate (§6.1) does the filtering. In a 30-day sample, 168 of 214 listings across the Back-End and DevOps feeds were marked "Anywhere in the World".

### 4.0 Per-profile Himalayas queries

Each evaluated profile gets its own query list, built in this order and then deduplicated case-insensitively:

1. Common queries: `backend engineer`, `tech lead`. Bare `python` is not a common query.
2. Every title in that profile's `role_tiers`, highest points first, in the order written inside a tier.
3. The two highest-weight skills, ties broken by profile order. Each becomes `"<skill name> <top role title>"`, where the top role title is the first title of the highest-points tier.

`run` uses enabled profiles. `dry-run` uses every profile unless `--profile` is given. Distinct query strings are fetched once per run. When a query returns a job, that job is linked to every profile whose query list contains the query. A job found by two profiles is a candidate for both.

A profile's candidates are the linked jobs posted within the last 30 days. If a profile has no links yet, evaluation falls back to every stored job in that window until the next fetch writes the links. Fallback evaluation writes scores, not search links. Only fetch inserts `profile_job_matches` rows. Gates and scoring still run on the candidate set; the role gate in §6.1 drops titles that match none of that profile's role tiers.

If a candidate was already evaluated for that profile, `profile_version` is unchanged, and the job fingerprint is unchanged, the stored evaluation is reused, including its matched skills. The fingerprint covers title, company, regions, description, tags, pay and posted time.

For each country in `eligible_regions` (not `Worldwide`, `APAC` and other areas), every query is sent with that `country` filter. The common queries and the profile's top role title are also sent without it, to find jobs that name no country. With no country listed, nothing is filtered. In a trial, unfiltered searches had 0–3 of 20 results open to India; filtered ones had 20 of 20.

### 4.1 Observed source behaviour

The queries live in configuration, so adjusting them is a config change, not a code change. The findings below come from trial calls and describe the APIs as observed; an API can change, so recheck after any unexpected result. Findings from a new trial are written here (AGENTS rule 4).

Himalayas, with a 2-second pause between requests:

- Response shape: top-level `comments`, `updatedAt`, `offset`, `limit` (20), `totalCount`, `jobs`. Job keys include `applicationLink`, `categories`, `companyName`, `currency`, `description` (HTML), `employmentType`, `guid`, `locationRestrictions`, `maxSalary`, `minSalary`, `pubDate` (unix seconds), `salaryPeriod`, `seniority` (list), `timezoneRestrictions` (list of ints) and `title`.
- `guid` is unique per job and is the Himalayas listing URL. `applicationLink` is a different Himalayas URL. The adapter uses `guid` as `source_job_id` and `source_url`.
- `totalCount` is capped at 5000. `q=backend engineer` and `q=python` both reported 5000. `q=tech lead` reported 644, while `q=tech` reported 2012, so a two-word `q` is closer to AND than OR, but matching is not limited to the title: only 11 of 20 `tech lead` page-1 titles contained both words.
- `salaryPeriod` values seen: `annual`, `monthly`, `hourly`. `employmentType` values seen: `Full Time`, `Contractor`, `Temporary`, `Part Time`, `Intern`.
- `country=India` and `country=IN` both narrowed `backend engineer` from 5000 to 636, and every job on that page listed India. The filter is useful later; queries now use it (§4.0), with a few unfiltered searches kept.
- A dry-run fetched 96 jobs from `backend engineer`, `tech lead` and `python`. `tech lead` also returned sales and marketing "lead" roles; `python` also returned SEO and analyst roles. Two profiles then selected no jobs. That is why Himalayas search is now per profile (§4.0) and why a title that matches no role tier is excluded (§6.1).
- `page=0` behaves like page 1. Page 251 still returned 20 jobs after `totalCount` 5000. Page 9999 returned an empty `jobs` list. The adapter still stops on an empty page and on `max_pages`.
- A listing with a blank `guid` or a missing or non-numeric `pubDate` is skipped.

Jobicy:

- `/api/jobs` works; `/api/v2/remote-jobs` answers with a migration notice.
- `industry=engineering` returned 21 jobs for `geo=apac`, 3 for `anywhere` and 2 for `india`, all posted within the previous six days.
- Its terms ask for credit, a direct link, and apply buttons that go to the job URL.

RemoteOK:

- `tags=python,golang` means AND: it returned 6 jobs, exactly the overlap of the 20 for `python` and the 24 for `golang`. Each skill is therefore its own query.
- `tags=backend` returned 13. Of the 57 listings from the three single tags, before removing overlap, 9 were posted within 30 days.
- The first array element is the terms notice, which asks for a follow link and the name Remote OK.
- Salaries are yearly US dollars; the API sends no currency or period, and 0 means no salary.

We Work Remotely, listings posted within 30 days that the Back-End and DevOps feeds did not have:

- Programming: 22, of which 17 were marked worldwide. All Other: 214, of which 151.
- Full-Stack had 252 (138 worldwide). It is not used, because many of its titles are likely to fail the role gate.

For Jobicy and RemoteOK, a query with no `name=value` parameter is not sent, and a response whose listings can none of them be read counts as a failed query.

### 4.2 Pagination

- Fetch one page per query, sorted by most recent.
- Fetch the next page only if every job on the current page is new (not already stored).
- Never fetch more than 3 pages per query (configurable cap).
- "Already stored" is decided from jobs that were in the database at the start of the run. Writing a page during the run does not stop later pages of that same run.
- If the previous Himalayas fetch did not finish, including when a query failed after retries (a failure in a source without paging does not count), the next fetch fetches up to the page cap even when some jobs are already stored, so later pages are not skipped. `preview` and `send` do not clear that incomplete-fetch state.

### 4.3 Etiquette

- A fixed, descriptive User-Agent on every request.
- Himalayas queries run one at a time, with a random 1–2 seconds between requests. Running 3 at a time drew HTTP 429 in a trial.
- A 1–2 second delay between requests to the same source when queries are not run in parallel (the client defaults to 2 seconds).
- Exponential backoff on HTTP 429 and transient 5xx responses.
- No live API calls in tests; tests use recorded fixtures.

### 4.4 Attribution

- Every job keeps its source listing URL (`source_url`).
- Each job in the email names its source (`via Himalayas`).
- Before Job Digest ever becomes a public newsletter, each source's terms on redistribution are rechecked.

### 4.5 Source-specific location data

- **Himalayas:** `locationRestrictions` and `timezoneRestrictions`; an empty list means worldwide / any timezone.
- **RemoteOK:** the free-text `location` field, split on commas. Indian cities become `India`. Empty means unknown, so the job is kept. `Anywhere`, `Anywhere in the World`, `Worldwide` or `Global` anywhere in the field means no restriction; brackets, semicolons and spaced dashes separate places like commas do, a plain `Remote` is ignored, and a leading `Remote in` or `Remote within` is removed. An unrecognised place is kept as written.
- **Jobicy:** the `jobGeo` field, split on commas. `Anywhere` means worldwide (an empty list). Indian cities become `India`. Worldwide words, brackets and `Remote` are read as for RemoteOK.
- **WWR:** the `region` element of the RSS item. `Anywhere in the World` means worldwide (an empty list); `USA Only` and `UK Only` become `United States` and `United Kingdom`; any other `X Only` becomes `X`. The `country` and `state` elements are ignored. When the element means worldwide, a place tag in the title, such as `(Mexico)` or `| USA |`, sets the region instead.

## 5. Normalization

### 5.1 Job fields

Every listing, whatever its source, is converted into this shape. All labels are stored even when the email does not show them.

| Field | Meaning |
|---|---|
| `source` | Source identifier (`himalayas`, `jobicy`, `remoteok`, `wwr`) |
| `source_job_id` | The source's own ID for the listing |
| `source_url` | The listing page on the board (attribution) |
| `apply_url` | Direct apply link |
| `title` | Title as published |
| `title_normalized` | Normalized title (§5.2) |
| `company` | Company as published |
| `company_normalized` | Lowercased, punctuation-free company name |
| `employment_type` | Full-time, contract, etc. |
| `seniority` | From the source's field if present, otherwise from title keywords |
| `regions` | List of eligible regions/countries; empty when unparseable (shown as `–`) |
| `timezone_restriction` | Stored as published; unused in v1 scoring |
| `pay_min`, `pay_max` | Numbers when listed |
| `currency` | As listed; never converted |
| `pay_period` | `hour`, `month` or `year` |
| `pay_raw` | Original pay text |
| `posted_at` | Publication time (UTC) |
| `first_seen_at`, `last_seen_at` | When Job Digest first and last saw the listing (UTC) |
| `description` | Plain text; kept in full (no retention job, §10.3) |
| `tags` | Source tags |
| `also_on` | Other sources where the same job appeared (§5.4) |

Per-profile results of evaluation (status, score, matched skills, exclusion reason, config version) are stored separately from the job itself; see §10.

### 5.2 Title normalization

- Lowercase.
- Expand abbreviations: `Sr.` / `Sr` → `senior`, `Jr.` → `junior`, `Eng.` → `engineer`, and similar.
- Strip location and remote suffixes such as `(Remote)`, `– Germany`, `- Remote, APAC`. A dash suffix is cut only when it names a known place or remote word, and a hyphen inside a word is never a separator.
- `back-end` and `back end` become `backend`; `full-stack` and `full stack` become `fullstack`.
- Gates and scoring normalize the raw title and the profile's role titles the same way. A change to these rules scores stored jobs again.
- Ignore punctuation and collapse whitespace.

### 5.3 Seniority

Taken from the source's structured field when one exists. Otherwise inferred from title keywords (`senior`, `staff`, `lead`, `principal`, and so on).

### 5.4 Deduplication

- Two listings are the same job when their **normalized company** and **normalized title** both match. There is no date condition.
- The richest copy is kept: one with pay listed and regions parsed beats one without.
- The other copies are recorded in the kept job's `also_on` field.

A job with no company or title never matches.

Each stored listing that is a copy points at its original in `duplicate_of`; the original's is empty. A copy has the same company and title as the original, from any source, and was posted within the maximum job age of it. A listing further apart starts a new original. The original is the listing seen first, with ties going to the lower id. A copy never points at another copy, and nothing is deleted. On every run, after any fetch and before sending, the marks are worked out again for all stored listings.

The digest does not merge copies. For each profile a job and its copies are one group:

- Copies that fail the profile's gates or are below `min_fit` are ignored, so a closed original never hides an open copy.
- If any copy in the group was already sent to the profile, nothing from the group is sent.
- A listing with the same company and title as a job sent to the profile within the maximum job age is not sent, even when it is marked as a new original.
- One email never holds the same company and title twice.
- Otherwise one copy is sent: a Himalayas copy first, then one posted within `recent_days`, then the higher score, then the newer date.

### 5.5 Closed jobs

A job is marked `closed` only when its source returns a complete feed (one that lists every open job) and the job is missing from a successful fetch. Each source adapter declares `complete_feed`, `false` by default; it is set to `true` only after a trial confirms the feed is complete.

Sources that return only a recent window (typically Himalayas, RemoteOK and Jobicy) never close jobs: a job missing from them has most likely aged out of the window, not closed. A failed or empty fetch never closes anything. For those sources the 30-day age gate (§6) limits how long a job can stay a candidate.

## 6. Gates (hard filters)

Gates run once per profile. A job that fails any gate for that profile is stored with status `excluded` and an `exclusion_reason` naming the gate. The excluded role types, levels and languages come from the merged profile (`exclude`; see §2.4 and `profile.example.yaml`). A job passes for a profile only if all of these hold:

1. It is remote.
2. It is open to the profile's eligible regions, or its regions are unknown (§6.2).
3. Its title matches at least one of that profile's role-tier titles (§6.1).
4. Its title does not name an excluded role type (`exclude.roles`, for example frontend or full-stack).
5. Its title does not name an excluded level (`exclude.levels`, for example principal).
6. Its title does not name an excluded language (`exclude.title_languages`).
7. It was posted within `max_age_days` (30 by default).
8. It is not closed.
9. It has never been sent to this profile before.

Title matching for exclusions is case-insensitive and on whole words; multi-word entries match as phrases. `Java` excludes "Java Developer" and does not exclude "JavaScript Engineer".

Himalayas and We Work Remotely list only remote jobs, so every listing from them is treated as remote. A source that also lists on-site jobs gets its own remote check when it is added.

### 6.1 Role domain

- The target domain is defined by the profile's role tiers (§7.1). A job whose title matches no tier is excluded with reason `role` before scoring.
- A skill is never a domain: a job that mentions a skill but matches no role tier must not qualify on the skill alone. `validate-profile` warns, per profile, if `min_fit` is low enough for that to happen (§7).
- All employment types are included.
- Levels are included or excluded through `exclude.levels`.

### 6.2 Region eligibility

Eligible regions come from the profile (`eligible_regions`): for example the user's country, its wider regions, and Worldwide/Anywhere.

1. Use the source's structured location fields first.
2. Then run a keyword pass over the description for restrictions such as "US only", "EU", "must reside in", and timezone phrases.
3. Drop a job only when regions were parsed **and** none of them is eligible.
4. If nothing can be parsed, store an empty region list (shown as `–`) and keep the job.
5. Record where the regions came from (`region_source`: structured field, description keywords, or none), so parser quality can be measured.

A job whose regions are `["United States"]` is excluded for a profile eligible for India. A job whose regions are `["United States", "India"]` is kept. An empty Himalayas `locationRestrictions` list is stored as worldwide and is kept only when the profile lists a worldwide region. Unknown regions still pass.

The share of jobs left with `–` shows whether the parser is good enough; `region_source` makes it measurable.

## 7. Scoring

Jobs that pass a profile's gates are scored from 0 to 100 against that profile. Every point value below is a default that the profile can override (`scoring`).

| Component | Points | What it measures |
|---|---|---|
| Role fit | up to 40 | How well the title matches the roles the user wants |
| Skills fit | up to 40 | How much of the user's weighted skills the job asks for |
| Completeness | up to 20 | Region known (10) and pay listed (10) |
| Other-language penalty | −20 | Subtracted from fit (§7.5) |

```
fit   = clamp(role_fit + skills_fit − language_penalty, 0, 80)
total = fit + completeness                      (0–100)
```

`min_fit` (§8) is checked against `fit`, never against `total`. Completeness cannot rescue a weak match; it only lifts complete listings above incomplete ones. `validate-profile` warns when `min_fit` is low enough that skills alone (without a role match) could reach it.

Each evaluation stores the `profile_id` and `profile_version` that produced it and the full breakdown (§7.6).

`score` is `total`. Selection ranks by `score` and filters by `fit`.

### 7.1 Role fit (up to 40)

The profile lists role tiers, each with points and titles. A job gets the points of the highest tier whose title matches its normalized title (§5.2). A title that matches no tier gets 0. Leadership roles (tech lead, staff, engineering manager) are ordinary tiers; where they sit is the user's choice.

Illustrative shape; the real tiers live in the profile:

| Tier | Points | Example titles |
|---|---|---|
| Exact | 40 | Tech Lead, Staff Engineer, Engineering Manager |
| Generic senior | 30 | Senior Software Engineer |
| Adjacent | 18 | Senior SRE, Senior Data Engineer |
| No seniority | 10 | Backend Engineer |

### 7.2 Skills fit (up to 40)

Each skill in the profile has a `weight`, optional aliases and optional matching options (§7.3).

```
matched_weight = Σ weight(skill) × location_factor(skill)
skills_fit     = 40 × min(1, matched_weight / skills_saturation)
```

- **Saturation, not a share of everything.** A listing names a handful of skills, not all of the user's. `skills_saturation` is the matched weight that already counts as a full match. Default: half of the total weight; each profile can override it.
- **Location factor.** 1.0 when the skill appears in the title or tags; 0.5 when it appears only in the description; 0.25 when that skill's match sits in the same sentence as "nice to have", "bonus" or "preferred".
- Each skill counts once.
- **Weights** express how safely the user can discuss a skill: high for strong skills, low or zero for skills only touched briefly.

### 7.3 Matching rules and checks

No LLM is involved at send time, so keyword matching must be conservative and tested.

- Matching is on word boundaries, never substrings, and case-insensitive by default.
- A generic word is never an alias on its own. "distributed" appears in "we are a distributed team"; the alias is "distributed systems". "agents" also matches "customer support agents"; the alias is "AI agents" or "LLM agents".
- Per-skill options for ambiguous names: `case_sensitive` (a short name such as `Go`), `require_near` (a context word that must appear close by), and `scope: title_tags` (count only title or tag matches; for vendor names that appear in company blurbs).
- **Fixture checks:** a test suite holds known false positives that must not match ("remote-first distributed team", "go-to-market", "customer support agents") and known true positives. Every false positive found while calibrating is added as a fixture before the rule is changed.

### 7.4 Completeness (up to 20)

- **Region known (10):** the job's regions (structured field first, then the description, §6.2) are not empty and include one of the profile's eligible regions. A job whose regions are unknown (`–`) gets 0. A profile that accepts worldwide jobs also gets the points for a job listed as worldwide.
- **Pay listed (10):** the job has a pay amount or pay text. Amounts are never compared in v1.

The points are `scoring.region_known` and `scoring.pay_listed` in the profile.

### 7.5 Other-language penalty (−20)

Applied to fit when the job names a programming language that is not one of the profile's `primary_languages` and names none of the primary ones. The penalty is `scoring.language_penalty`.

- **Where it looks:** the title, the tags and the description. A mention of a primary language anywhere means no penalty, so "Python or Go" gets none for a Python profile.
- **Which languages:** a built-in list of well-known programming languages (`processing/languages.py`). A language outside the list is never penalised. Ambiguous names (`Go`, `Swift`, `Rust`, `Dart`) count only with this capitalisation, and bare `Go` only in the title or tags; `Golang` always counts.
- **Language families:** JavaScript and TypeScript count as one family, so a TypeScript profile is not penalised for a JavaScript job.
- **No primary languages:** a profile with an empty `primary_languages` list is never penalised.
- A job that names no known language is never penalised.

The split between gates and penalties is deliberate: an excluded language **in the title** is a gate (§6); a different language **required in the description** is a penalty.

### 7.6 Score breakdown

Every evaluation stores a breakdown: the matched role tier and points, each matched skill with where it matched and its factor, the completeness parts, the penalty, `fit`, `total` and the region source. `dry-run` and the `explain` command print it (§12). Breakdowns are stored, never logged (SECURITY.md).

---

## 8. Selection

Selection runs once per profile:

1. **Recent bucket first:** jobs posted within the last 7 days (configurable).
2. Only if the recent bucket holds fewer than 10 jobs, add jobs posted 8–30 days ago.
3. Drop jobs whose `fit` (§7) is below that profile's `min_fit` (configurable).
4. Sort by total score; break ties by newer `posted_at`.
5. Take the top 10.
6. Never include a job already sent to this profile (sent history keyed by `user_id` + `profile_id` + job, or a stored evaluation status of `sent`). The same job may be sent to two different profiles.

On a thin day, send whatever qualifies, with a note at the top. On an empty day, send a short "no matches today" email.

Selected jobs become `sent` for that profile. Jobs that passed the gates but were not selected become `eligible_not_sent` and remain candidates for later days while they are within 30 days.

## 9. Email

### 9.1 Delivery

- One email per enabled profile per day, in the morning of the profile's timezone. The schedule is one cron line in UTC (default 02:15 UTC); GitHub may start scheduled runs late.
- Every profile email goes to `NOTIFY_TO`. Recipients never see each other's addresses. Friends, when added later, each run their own fork.
- Sent over SMTP. A simple setup sends from your own Gmail to your own address with an app password (see ARCHITECTURE.md).
- Job titles and companies containing `<`, `&` or quotes are HTML-escaped. Links use only `http(s)` URLs; any other apply URL is rendered as plain text.

### 9.2 Content

The layout is compact. Per job:

- **Line 1:** job title (linked to the apply page) — company · score.
- **Line 2:** employment type · seniority · regions (`–` if unknown) · pay with period · age (`3d ago`) · `via <source>`.
- **Line 3:** matched skills.

Around the list:

- **Thin-day note** at the top when fewer than 10 jobs qualify.
- **Source-failure footer** naming any source that failed today. `preview` and `send` use the latest fetch run for that footer.
- Older jobs (8–30 days) are not in a separate section; their age label marks them.
- The score is shown after the company name.

Illustrative shape:

```
Staff Backend Engineer — Acme · 72
Full-time · Staff · Worldwide · $150–180k/yr · 1d ago · via Himalayas
Python, Go, AWS

Senior Software Engineer — Foo · 58
Contract · Senior · APAC · $70–90/hr · 12d ago · via We Work Remotely
Python, Postgres
──────────
Himalayas was unavailable today.
```

### 9.3 Template

Subject lines:

- With jobs: `[<name>] Job Digest — <n> jobs · <date in profile timezone>`
- Empty day: `[<name>] Job Digest — no matches today`

The body is a plain compact list plus an HTML alternative. The content in §9.2 is the agreed baseline.

### 9.4 Time display

Everything is stored in UTC and converted to the profile's timezone (for example `Europe/Berlin`) only when rendering.

## 10. Storage

### 10.1 What is stored

Every fetched job is stored, regardless of score. There is no storage threshold.

Jobs are written in batches, one batch per fetched page, not one statement per job. If a batch fails, each row in that batch is retried on its own so one bad row cannot discard the others. A row that still cannot be stored is skipped; the run continues and keeps every row that succeeded. Failed rows are recorded with the source, the source job id and a reason.

Evaluations for one profile are written in one batch: existing rows are loaded together, then updated or inserted. Match fingerprints for that profile are loaded and updated in batches. Evaluation updates an existing match row; it does not insert one.

Source-provided strings whose length is not under our control are stored as text: `source_job_id`, URLs, titles, company names, descriptions, `employment_type`, `seniority`, `currency`, `pay_period` and `timezone_restriction`.

| Table | Holds |
|---|---|
| `jobs` | One row per listing (fields in §5.1); `duplicate_of` marks copies (§5.4). Every job reference in the tables below is a foreign key to it |
| `profile_job_matches` | Per `user_id` + `profile_id` + job: last seen by that profile's search, `profile_version`, job fingerprint, `evaluated_at` |
| `job_evaluations` | Per `user_id` + `profile_id` + job: `status`, `fit`, `score`, `score_breakdown` (JSON), `matched_skills`, `exclusion_reason`, `region_source`, `profile_version`, `evaluated_at` |
| `sent_history` | Per `user_id` + `profile_id` + job: when it was sent and in which run |
| `fill_attempts` | One row per job per Wingman fill run (WINGMAN §6); written only by `job-digest fill` |
| `job_status` | Per `user_id` + job: current application status, optional note, updated time (§13) |
| `job_status_history` | One row per status change: `user_id`, job, status, changed time |
| `job_verdicts` | Per `user_id` + `profile_id` + job: good or bad, updated time |
| `runs` | One row per run: start/end time, outcome, per-source fetch stats (counts, HTTP status, duration), the funnel (§10.5), counts per status |

`profile_job_matches`, `job_evaluations` and `sent_history` use the primary key `(user_id, profile_id, job_id)`. `source_job_id` is stored as text because some sources, including Himalayas, use a full listing URL as the id.

Each run records whether fetching finished. A crash after some pages have been stored keeps those pages.

### 10.2 Statuses

| Status | Meaning |
|---|---|
| `sent` | Included in that profile's digest |
| `eligible_not_sent` | Passed that profile's gates but not selected (yet) |
| `excluded` | Failed a gate for that profile; `exclusion_reason` says which |
| `closed` | No longer in its source feed |

### 10.3 Retention

- No retention job for now: every field, descriptions included, is kept. At the measured growth (BENCHMARKS.md) the free database lasts well over a year.
- If growth changes that, add a job that strips descriptions after a set number of days (the other fields stay) and update this section first.
- Old records stay queryable from the CLI.

Check the database size with the query in [HOWTO.md](HOWTO.md) and record the numbers in [BENCHMARKS.md](BENCHMARKS.md). Compare growth against earlier rows before deciding whether retention is needed.

### 10.4 Profile versioning

Each profile carries its own `profile_version`. Every score stores the `profile_id` and the version that produced it, so a change in one profile's weights can be traced to its effect on results.

### 10.5 Observability

Tuning needs data, so the database keeps what logs may not (SECURITY.md):

- **Per evaluation:** the score breakdown (§7.6) and the region source (§6.2).
- **Per run:** the funnel (fetched → deduplicated → excluded per gate → scored → below `min_fit` → selected → sent) and per-source stats (counts, HTTP status, duration). The stored funnel includes `excluded_by_gate`, `did_fetch` and, on fetch runs, `fetch_complete`. Funnel counts may be kept per profile; logs still carry counts only. For Himalayas it also includes, per query, the requests made, ids of the jobs returned, and whether it failed. Query strings are stored in the database and never logged. `new` counts each job once.
- **Evaluation progress:** logs report profile index, candidate counts, evaluated counts, and how many evaluations are being written. They do not name the profile or any job.
- **Store failures:** logs carry the failure count only. A local `run` or `dry-run` lists each failed source job id and the reason. These commands already refuse to run inside GitHub Actions when they print job content; `run` in Actions prints the count only.
- **Reading it:** through local read-only CLI commands (§12), which refuse to run inside GitHub Actions.

Public workflow logs carry only counts and non-identifying diagnostics such as gate names with counts, HTTP status codes and durations.

## 11. Operator alerts

Alerts are separate from the digest and never appear in it.

- Enabled by default (`alerts.enabled`, overridable by environment variable).
- Sent to `ALERT_TO`, falling back to `NOTIFY_TO` when unset.
- Triggered by:
  - a source returning zero jobs for several consecutive runs (`alerts.silent_runs`, default 3, overridable by environment variable);
  - a failed database migration;
  - the database being unreachable (the email step does not need the database, so this alert can still be sent).
- After an alert, the workflow fails so GitHub's own failed-run notification also fires (an account setting).

## 12. Commands

| Command | What it does |
|---|---|
| `job-digest fetch [--profile ID ...] [--enabled]` | Fetches Himalayas for the chosen profiles and stores the pages. Does not evaluate or send. Default: every profile. `--enabled`: enabled profiles only |
| `job-digest preview [--profile ID ...]` | Evaluates jobs already stored and prints each rendered email with scores. Does not fetch or send. Evaluates every profile unless `--profile` is given. Local only — refuses to run inside GitHub Actions |
| `job-digest send` | Evaluates jobs already stored and sends one email per enabled profile. Does not fetch |
| `job-digest run` | The full daily pipeline (§3) for every enabled profile: fetch, then send |
| `job-digest dry-run [--profile ID ...]` | Fetch, then preview. Local only — refuses to run inside GitHub Actions |
| `job-digest export-review` | Writes `review/<profile>.csv` from stored evaluations: every job sent, the 30 best unsent and the 15 newest rejections per reason, with an empty `verdict` column. Verdicts already typed are kept on rewrite. Local only — refuses to run inside GitHub Actions. The files are private and gitignored |
| `job-digest explain JOB [--profile ID ...]` | Prints a stored job's status and score breakdown for each profile (or the given ones): role tier and points, each matched skill with where it matched and its factor, skills points, language penalty, `fit`, region and pay points, `total`, region source and profile version. `JOB` is the job id or its exact listing or apply URL (the `url` column of `export-review`). Local only — refuses to run inside GitHub Actions |
| `job-digest funnel [--runs N]` | Prints the stored funnel of the last N runs (default 7): fetched, new, excluded, scored, below `min_fit`, selected, sent, store failures, excluded per gate and per-source counts. The counts cover all profiles of the run together. Local only — refuses to run inside GitHub Actions |
| `job-digest queries [--runs N]` | Prints one line per Himalayas query over the last N runs that saved query stats (default 7): requests, jobs returned, jobs only that query found, how many are good (passed an owning profile's gates with `fit` at or above its `min_fit`), and `drop`. Queries marked `drop` can all be removed together: every good job stays findable by a remaining query of the same profile. A query that failed in every run is not marked, and queries no profile searches any more are left out. Removal candidates come first. Local only — refuses to run inside GitHub Actions |
| `job-digest dupes [--days N]` | Compares stored jobs posted in the last N days (default: the maximum job age). Exact matches are listings with the same company and title (the digest sends one of each such group posted within the maximum job age). Near matches are pairs it keeps apart that have the same or a variant company name and share at least 60% of title words; a variant is equal once legal suffixes are removed, or one name being the leading words of the other. Prints only a summary: counts by cross-source and same-source, how many exact groups share a region, and the most repeated companies. Writes every group and pair to `review/dupes.txt`, replaced on each run; the file is private and gitignored. Changes nothing stored. Local only — refuses to run inside GitHub Actions |
| `job-digest answer [FILE] [--profile ID] [--answers PATH]` | Matches questions (one per line, from `FILE` or standard input) to `private/answers.yaml` and prints `MATCH`, `UNSURE` or `NO MATCH` for each (WINGMAN §5). Records unanswered ones in `private/unmatched.yaml`. Local only: refuses to run inside GitHub Actions |
| `job-digest web [--port N] [--answers PATH]` | Serves the local app on `127.0.0.1`, port 8765 by default: the Wingman tabs (WINGMAN §5.1) and the job tracker (§13). Local only: refuses to run inside GitHub Actions |
| `job-digest fill JOB [JOB ...] [--live] [--answers PATH]` | Fills the application form of each stored job in one browser session; dry run unless `--live`. Never submits (WINGMAN §6). Local only: refuses to run inside GitHub Actions |
| `job-digest fill-stats` | Prints fill attempts and outcomes per host and per company (WINGMAN §6). Local only: refuses to run inside GitHub Actions |
| `job-digest feedback [--profile ID ...]` | Prints each profile's good and bad verdict counts by score band, role tier and matched skill (§13.3). Local only: refuses to run inside GitHub Actions |
| `job-digest validate-profile` | Checks every profile for errors; also the first step of every workflow run. In GitHub Actions it prints counts and generic messages only |

Make targets wrap these commands and the routine developer and setup steps. `make` with no target lists them all by group.

| Group | Target | What it does | Arguments |
|---|---|---|---|
| Pipeline | `validate` | Check the profile and local config | |
| Pipeline | `fetch` | Download listings and store them | `PROFILE` |
| Pipeline | `preview` | Print emails from stored jobs, send nothing | `PROFILE` |
| Pipeline | `preview-fresh` | `validate`, `fetch`, `preview` | `PROFILE` |
| Pipeline | `send` | Send real email from stored jobs. Confirms | |
| Pipeline | `daily` | `validate`, `fetch --enabled`, `send`. Confirms | |
| Inspect | `explain` | One job's status and score | `JOB` (required), `PROFILE` |
| Inspect | `funnel` | Counts per stage over recent runs | `RUNS` |
| Inspect | `dupes` | Likely duplicate stored jobs | `DAYS` |
| Tuning | `export-review` | Write the review CSV | |
| Tuning | `feedback` | Good and bad verdict counts | `PROFILE` |
| Tuning | `queries` | Which queries bring no good job | `RUNS` |
| Pages | `web` | Local app: answer forms and track jobs | `PORT` |
| Setup | `init` | Create `.env` and `profile.yaml` from the examples | |
| Setup | `doctor` | Report what is installed and present | |
| Setup | `setup` | Install dependencies and pre-commit hooks | |
| GitHub | `push-profile` | Validate, then set the `JOB_DIGEST_PROFILE` secret. Confirms | |
| GitHub | `trigger` | Start the digest workflow, which sends email. Confirms | |
| GitHub | `logs` | Show the latest digest run | |
| Code | `format` | Format the code | |
| Code | `lint` | Format check and lint, no changes | |
| Code | `typecheck` | mypy on `src` | |
| Code | `check` | `lint`, `typecheck`, `test`, pre-commit on all files | |
| Tests | `test` | All tests with a throwaway Postgres | |
| Tests | `test-fast` | Tests without Docker; Postgres tests are skipped | |
| Tests | `test-db` | Start the test database | |
| Tests | `test-db-stop` | Remove the test database | |

- **Confirmation:** `send`, `daily`, `trigger` and `push-profile` say what will happen and ask the user to type the target name. Anything else, or no terminal, aborts with a non-zero exit. There is no bypass. `daily` asks once, before fetching.
- **`daily`:** a partial fetch still runs `send`, then the target exits non-zero.
- **`init`:** never overwrites an existing file. New files are readable by the owner only.
- **`doctor`:** checks `git`, `uv`, `docker`, `gh` and its login, `.env`, `profile.yaml` and `private/answers.yaml`. It reports presence only and reads no private file. It exits non-zero only when `uv`, `.env` or `profile.yaml` is missing.
- **GitHub targets:** they act on the repository named by the `origin` remote, so a fork never touches the upstream repository. The confirmation names that repository.

`run`, `fetch` and `send` upgrade the database schema once when they start, and `web` upgrades it when the Jobs tab is first opened. `preview` and `dry-run` never change it: if it does not match the code, they stop and say so. No other command upgrades it, except `fill` for its own table. After a successful fetch, `preview` and `send` reuse the stored jobs and do not call Himalayas.

On a local run, `job-digest` itself also loads `.env` when the file exists, and prefers `profile.yaml` over `JOB_DIGEST_PROFILE` when the file exists. A value already set in the shell wins over `.env`, so one run can be overridden. GitHub Actions keeps using secrets only and does not read `.env` or `profile.yaml`. Make targets run from the repository root so those files are found.

Further read-only commands for querying stored data are added as needed. Any command that prints job content refuses to run inside GitHub Actions.

## 13. Job tracker

A tab of the local app to record which emailed jobs were good matches and where each application stands. Its data stays in the database.

### 13.1 Page

`job-digest web` prints a link with a per-run token and serves one page: a side menu, a list in the middle and a details panel on the right, the same for all four tabs: Answer form, Match feedback and New questions (WINGMAN §5.1), and Jobs. It opens on Answer form, and switching tabs keeps what was pasted, edited and filtered. At start, a database that is not SQLite gets one `SELECT 1` in the background, so that a sleeping host is awake by the first click; nothing is read or upgraded. The database is opened only when the Jobs tab is first used; if it or the profile configuration cannot be used, the Jobs tab shows the error and the other tabs keep working.

**Lists.** Every list is a table with sortable headers, a row count and rows per page (10, 25, 50 or 100; 50 at first; the browser remembers it for each tab). A sort or filter change returns to the first page. A click on a row, or on its main text, selects it; clicks on its links and controls do not. Every score column is headed Match and shows a pill from 0 to 100, green from 80 and amber from 50. Good and bad are ✓ and ✗.

**Jobs.** One row for each job sent to each profile, ordered by sent date and then match, both descending. The Sent, Profile, Job, Match, Status and Applied headers re-sort it; a job with no score counts as lowest. Jobs already in sent history appear without any marking. Jobs that were never emailed are not listed and cannot be added.

| Column | Content |
|---|---|
| Sent | Date, in the profile's timezone |
| Profile | Profile name |
| Job | Title, company and an apply link |
| Match | Stored score, `–` if it is no longer stored |
| Verdict | Good, bad or blank |
| Status | One of §13.2 |
| Applied | Days since the status last became `applied`; `–` if it never did, or if the status is now `new`, `saved` or `skipped` |
| Note | Optional free text, at most 500 characters |

The table filters by profile, status and verdict. A change saves at once. A note that did not save keeps a red border. Ticked rows can be given one status, marked good or bad, in one request; if any of them was not sent, none changes. The ticks stay across pages and are cleared by a filter change. Job text is shown as text, never as markup, and only `http(s)` links are clickable.

**Notifications.** Every save reports in a notice floating at the top right, with its own close button and a Clear all button above. Running and failed notices stay; successful ones close after 6 seconds.

**Panel.** It shows the selected row, or an overview. A second click, the close button or filtering the row out returns to the overview. Prev and Next move to the neighbouring row in the table's order, turning pages.

- **Job detail:** role tier and points; skills points with each matched skill, where it matched and its factor; other-language penalty; `fit`; region and pay points; total; profile version and date scored. It is the latest stored score, which can differ from the one at send time. A job with no stored score says so.
- **Jobs overview:** counts for the rows the filters show, saying how many rows they hide. Progress: jobs sent, jobs applied to (those with an "Applied" age), average stored score and jobs by status, where a job sent to two profiles counts once except in the average. Verdicts: good and bad by score band, role tier and matched skill, as in §13.3, where each profile's verdict counts.

The side menu and the panel each collapse and expand from a button on their border, and the browser remembers it. A collapsed menu keeps a short label for each tab.

**Layout.** The page fills the window: the table and the panel each scroll inside it, and table headers stay in view. A very short window scrolls the page instead. A narrow table folds Profile and Applied into the Job cell, and a very narrow one shows each row as a card, without the headers. On a small window the menu is on top and the panel is a sheet from the bottom, a thin bar until a row is selected or it is opened.

### 13.2 Verdict and status

Verdict and status are independent: a good match may be skipped without counting against scoring.

- **Verdict** belongs to a profile and a job, because it tunes that profile.
- **Status** and **note** belong to the job, because the owner applies once. A job sent to two profiles shows the same status and note in both rows.

| Status | Meaning |
|---|---|
| `new` | Emailed, not acted on (default) |
| `saved` | Want to apply |
| `applied` | Application sent |
| `interviewing` | Any round |
| `offer` | Offer received |
| `accepted` | Offer taken |
| `skipped` | Decided not to apply, or the posting closed first |
| `rejected` | The company said no |
| `withdrawn` | Pulled out, or declined the offer |

Any status can be set from any other. Each change is kept with its date. These statuses are separate from the pipeline statuses in §10.2.

### 13.3 Feedback report

`job-digest feedback` counts good and bad verdicts for each profile by score band, role tier and matched skill, to guide tuning. The Jobs overview (§13.1) shows the same counts for the rows on screen. It changes no score or setting.

Not included: buttons in the email, a hosted page, interview rounds, contacts, reminders, documents and salary negotiation.
