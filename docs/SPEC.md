# Job Digest — Product Specification

This document defines what Job Digest does. It is the source of truth for implementation: code follows this spec, and any deviation is agreed first and then written here.

Related documents:
- [ARCHITECTURE.md](ARCHITECTURE.md) — how the code is structured, configured and deployed
- [SECURITY.md](SECURITY.md) — privacy and security guards
- [PLAN.md](PLAN.md) — build milestones and the post-v1 backlog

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

Wingman (§14) is separate from the daily pipeline and is not part of the digest.

These are tracked in the backlog in [PLAN.md](PLAN.md).

### 2.3 Audience over time

1. **v1:** a single user (you), with one or more profiles.
2. **Next:** a few friends, each receiving their own separate email.
3. **Long term:** a configurable newsletter where each person sets their own domain, skills, roles and weights.

Until the newsletter exists, anyone else can run Job Digest by forking the repository and supplying their own credentials and profile (see the README and HOWTO.md).

### 2.4 First deployment (v0)

The first deployment implements a thin slice of this spec: one source (Himalayas), several profiles, the gates and scoring needed to pick a useful ten per profile, one email per enabled profile, and the daily schedule. What it includes and defers is listed in [PLAN.md](PLAN.md#thin-slice-v0--first-deployment). Everything deferred stays in scope for v1 and is added in later increments.

### 2.5 Profiles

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
5. **Deduplicate** across sources (§5.4).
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
| **Jobicy** | JSON API: `/api/v2/remote-jobs`; up to 100 jobs per call | `industry=engineering` with `geo=apac`, and with `geo=anywhere`; no keyword | 2 |
| **RemoteOK** | JSON API filtered by comma-separated tags; roughly the latest 100 per tag | `tags=python,golang`, `tags=backend` | 2 |
| **We Work Remotely** | RSS per category; no search | Back-End feed, DevOps feed | 2 |

Himalayas request count grows with the number of distinct per-profile queries and pages. The other sources stay at a handful of requests a day.

We Work Remotely has no search, so every job from its two feeds is a candidate for every profile; the role gate (§6.1) does the filtering. A trial on 2026-12-22 found 214 listings from the last 30 days across both feeds, 168 of them marked "Anywhere in the World".

### 4.0 Per-profile Himalayas queries

Each evaluated profile gets its own query list, built in this order and then deduplicated case-insensitively:

1. Common queries: `backend engineer`, `tech lead`. Bare `python` is not a common query.
2. Every title in that profile's `role_tiers`, highest points first, in the order written inside a tier.
3. The two highest-weight skills, ties broken by profile order. Each becomes `"<skill name> <top role title>"`, where the top role title is the first title of the highest-points tier.

`run` uses enabled profiles. `dry-run` uses every profile unless `--profile` is given. Distinct query strings are fetched once per run. When a query returns a job, that job is linked to every profile whose query list contains the query. A job found by two profiles is a candidate for both.

A profile's candidates are the linked jobs posted within the last 30 days. If a profile has no links yet, evaluation falls back to every stored job in that window until the next fetch writes the links. Fallback evaluation writes scores, not search links. Only fetch inserts `profile_job_matches` rows. Gates and scoring still run on the candidate set; the role gate in §6.1 drops titles that match none of that profile's role tiers.

If a candidate was already evaluated for that profile, `profile_version` is unchanged, and the job fingerprint is unchanged, the stored evaluation is reused, including its matched skills. The fingerprint covers title, company, regions, description, tags, pay and posted time.

For each country in `eligible_regions` (not `Worldwide`, `APAC` and other areas), every query is sent with that `country` filter. The common queries and the profile's top role title are also sent without it, to find jobs that name no country. With no country listed, nothing is filtered. On 2026-12-22, unfiltered searches had 0–3 of 20 results open to India; filtered ones had 20 of 20.

### 4.1 Query behaviour to confirm during the build

The queries live in configuration, so adjusting them is a config change, not a code change. These behaviours are confirmed by trial calls before the queries are finalized:

- Whether a multi-word Himalayas `q` means AND or OR.
- Whether a multi-tag RemoteOK filter (`python,golang`) means AND or OR.
- What Himalayas does with a `country` filter for the profile's country, and whether it is worth using.
- Whether a Himalayas `guid` is unique per job, and which `salaryPeriod` and `employmentType` values the API returns.

Himalayas trial on 2026-12-20, with a 2-second pause between requests:

- Response shape: top-level `comments`, `updatedAt`, `offset`, `limit` (20), `totalCount`, `jobs`. Job keys include `applicationLink`, `categories`, `companyName`, `currency`, `description` (HTML), `employmentType`, `guid`, `locationRestrictions`, `maxSalary`, `minSalary`, `pubDate` (unix seconds), `salaryPeriod`, `seniority` (list), `timezoneRestrictions` (list of ints) and `title`.
- `guid` is unique per job and is the Himalayas listing URL. `applicationLink` is a different Himalayas URL. The adapter uses `guid` as `source_job_id` and `source_url`.
- `totalCount` is capped at 5000. `q=backend engineer` and `q=python` both reported 5000. `q=tech lead` reported 644, while `q=tech` reported 2012, so a two-word `q` is closer to AND than OR, but matching is not limited to the title: only 11 of 20 `tech lead` page-1 titles contained both words.
- `salaryPeriod` values seen: `annual`, `monthly`, `hourly`. `employmentType` values seen: `Full Time`, `Contractor`, `Temporary`, `Part Time`, `Intern`.
- `country=India` and `country=IN` both narrowed `backend engineer` from 5000 to 636, and every job on that page listed India. The filter is useful later; queries now use it (§4.0), with a few unfiltered searches kept.
- A later dry-run on 2026-12-20 fetched 96 jobs from `backend engineer`, `tech lead` and `python`. `tech lead` also returned sales and marketing "lead" roles; `python` also returned SEO and analyst roles. Two profiles then selected no jobs. That is why Himalayas search is now per profile (§4.0) and why a title that matches no role tier is excluded (§6.1).
- `page=0` behaves like page 1. Page 251 still returned 20 jobs after `totalCount` 5000. Page 9999 returned an empty `jobs` list. The adapter still stops on an empty page and on `max_pages`.
- A listing with a blank `guid` or a missing or non-numeric `pubDate` is skipped.

RemoteOK AND/OR remains open until that source is built.

### 4.2 Pagination

- Fetch one page per query, sorted by most recent.
- Fetch the next page only if every job on the current page is new (not already stored).
- Never fetch more than 3 pages per query (configurable cap).
- "Already stored" is decided from jobs that were in the database at the start of the run. Writing a page during the run does not stop later pages of that same run.
- If the previous fetch did not finish, including when a query failed after retries, the next fetch fetches up to the page cap even when some jobs are already stored, so later pages are not skipped. `preview` and `send` do not clear that incomplete-fetch state.

### 4.3 Etiquette

- A fixed, descriptive User-Agent on every request.
- Himalayas queries run one at a time, with a random 1–2 seconds between requests. Running 3 at a time drew HTTP 429 in a trial on 2026-12-22.
- A 1–2 second delay between requests to the same source when queries are not run in parallel (the client defaults to 2 seconds).
- Exponential backoff on HTTP 429 and transient 5xx responses.
- No live API calls in tests; tests use recorded fixtures.

### 4.4 Attribution

- Every job keeps its source listing URL (`source_url`).
- Each job in the email names its source (`via Himalayas`).
- Before Job Digest ever becomes a public newsletter, each source's terms on redistribution are rechecked.

### 4.5 Source-specific location data

- **Himalayas:** `locationRestrictions` and `timezoneRestrictions`; an empty list means worldwide / any timezone.
- **RemoteOK:** free-text location field.
- **Jobicy:** geo field from the API.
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
| `description` | Plain text; stripped after the retention period (§10.3) |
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

Until milestone 4 adds merging, a copy is skipped instead, per profile and only across sources: a job is not selected if another source's copy was already sent to that profile, and a non-Himalayas job is not selected if a Himalayas copy reaches `min_fit` in the same run. A job with no company or title never matches.

### 5.5 Closed jobs

A job is marked `closed` only when its source returns a complete feed (one that lists every open job) and the job is missing from a successful fetch. Each source adapter declares `complete_feed`, `false` by default; it is set to `true` only after a trial confirms the feed is complete (milestones 2–3).

Sources that return only a recent window (typically Himalayas, RemoteOK and Jobicy) never close jobs: a job missing from them has most likely aged out of the window, not closed. A failed or empty fetch never closes anything. For those sources the 30-day age gate (§6) limits how long a job can stay a candidate.

## 6. Gates (hard filters)

Gates run once per profile. A job that fails any gate for that profile is stored with status `excluded` and an `exclusion_reason` naming the gate. The excluded role types, levels and languages come from the merged profile (`exclude`; see §2.5 and `profile.example.yaml`). A job passes for a profile only if all of these hold:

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

In v0 every Himalayas listing is treated as remote, so the remote gate is not applied until the other sources land.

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

The share of jobs ending up as `–` is measured during the build (milestone 5) to judge whether the parser is good enough.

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

- **Saturation, not a share of everything.** A listing names a handful of skills, not all of the user's. `skills_saturation` is the matched weight that already counts as a full match. Default: half of the total weight; calibrated in milestone 6.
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
3. Drop jobs whose `fit` (§7) is below that profile's `min_fit` (configurable; calibrated with dry runs).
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

Subject lines, settled 2026-12-20:

- With jobs: `[<name>] Job Digest — <n> jobs · <date in profile timezone>`
- Empty day: `[<name>] Job Digest — no matches today`

The body is a plain compact list plus an HTML alternative. Thin-day and empty-day wording, and any further visual polish, can still be adjusted in milestone 7. Until then, the content in §9.2 is the agreed baseline.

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
| `jobs` | One row per deduplicated job (fields in §5.1) |
| `profile_job_matches` | Per `user_id` + `profile_id` + job: last seen by that profile's search, `profile_version`, job fingerprint, `evaluated_at` |
| `job_evaluations` | Per `user_id` + `profile_id` + job: `status`, `fit`, `score`, `score_breakdown` (JSON), `matched_skills`, `exclusion_reason`, `region_source`, `profile_version`, `evaluated_at` |
| `sent_history` | Per `user_id` + `profile_id` + job: when it was sent and in which run |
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

- Job descriptions are stripped after about 90 days (configurable). All other fields are kept.
- Old records stay queryable from the CLI.

**Size benchmark** (measured 2026-12-23, Neon Postgres, 16 runs, Himalayas and WWR, profiles as then enabled). Run in the Neon SQL editor; it prints table names, row estimates and sizes only:

```sql
select relname, n_live_tup as approx_rows,
       pg_size_pretty(pg_total_relation_size(relid)) as total_size
from pg_stat_user_tables order by pg_total_relation_size(relid) desc;
```

| Table | Approx. rows | Size |
|---|---|---|
| `jobs` | 3,251 | 15 MB |
| `job_evaluations` | 7,047 | 1,848 kB |
| `profile_job_matches` | 5,530 | 1,616 kB |
| `sent_history` | 136 | 56 kB |
| `runs` | 16 | 32 kB |

About 4.6 KB per job, mostly descriptions, and roughly 1 MB of growth per daily run. At that rate Neon's free 0.5 GB lasts about 16 months. Rerun the query to compare growth against this table before deciding the retention window.

### 10.4 Profile versioning

Each profile carries its own `profile_version`. Every score stores the `profile_id` and the version that produced it, so a change in one profile's weights can be traced to its effect on results.

### 10.5 Observability

Tuning needs data, so the database keeps what logs may not (SECURITY.md):

- **Per evaluation:** the score breakdown (§7.6) and the region source (§6.2).
- **Per run:** the funnel (fetched → deduplicated → excluded per gate → scored → below `min_fit` → selected → sent) and per-source stats (counts, HTTP status, duration). The stored funnel includes `excluded_by_gate`, `did_fetch` and, on fetch runs, `fetch_complete`. Funnel counts may be kept per profile; logs still carry counts only.
- **Evaluation progress:** logs report profile index, candidate counts, evaluated counts, and how many evaluations are being written. They do not name the profile or any job.
- **Store failures:** logs carry the failure count only. A local `run` or `dry-run` lists each failed source job id and the reason. These commands already refuse to run inside GitHub Actions when they print job content; `run` in Actions prints the count only.
- **Reading it:** through local read-only CLI commands (§12), which refuse to run inside GitHub Actions.

Public workflow logs carry only counts and non-identifying diagnostics such as gate names with counts, HTTP status codes and durations.

## 11. Operator alerts

Alerts are separate from the digest and never appear in it.

- Enabled by default (`alerts.enabled`, overridable by environment variable).
- Sent to `ALERT_TO`, falling back to `NOTIFY_TO` when unset.
- Triggered by:
  - a source returning zero jobs for 2–3 consecutive runs;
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
| `job-digest answer [FILE] [--profile ID] [--answers PATH]` | Matches questions (one per line, from `FILE` or standard input) to `private/answers.yaml` and prints `MATCH`, `UNSURE` or `NO MATCH` for each (§14.5). Records unanswered ones in `private/unmatched.yaml`. Local only: refuses to run inside GitHub Actions |
| `job-digest validate-profile` | Checks every profile for errors; also the first step of every workflow run. In GitHub Actions it prints counts and generic messages only |
| `make validate` | Check the profile and local config |
| `make fetch` | Fetch Himalayas and store the pages |
| `make preview` | Evaluate jobs already in the database and print emails, without sending |
| `make send` | Evaluate jobs already in the database and send emails for enabled profiles |
| `make dry-run` | `validate` + `fetch` + `preview` |
| `make run` | `validate` + `fetch --enabled` + `send`. A partial fetch still runs `send`, then the target exits non-zero |

Migrate runs inside `fetch`, `preview` and `send`. After a successful fetch, `preview` and `send` reuse the stored jobs and do not call Himalayas.

On a local run, `job-digest` itself also loads `.env` when the file exists, and prefers `profile.yaml` over `JOB_DIGEST_PROFILE` when the file exists. A value already set in the shell wins over `.env`, so one run can be overridden. GitHub Actions keeps using secrets only and does not read `.env` or `profile.yaml`. Make targets run from the repository root so those files are found.

Further read-only commands for querying stored data are added as needed. Any command that prints job content refuses to run inside GitHub Actions.

## 13. Open questions settled during the build

| Question | Settled in |
|---|---|
| Himalayas AND/OR, `country` filter, `guid` uniqueness and salary/employment values | Settled: 2026-12-20 (SPEC §4.1) |
| RemoteOK multi-tag AND/OR | Milestone 3 |
| Production database and its SQLAlchemy driver | Settled: Neon Postgres with `psycopg` (ARCHITECTURE §5) |
| Several profiles per user, one email per enabled profile | Settled: 2026-12-20 (SPEC §2.5, §9) |
| Email subject line | Settled: 2026-12-20 (SPEC §9.3) |
| Share of jobs with unknown regions | Milestone 5 |
| `min_fit` and `skills_saturation` values | Milestone 6 / v0 calibration |
| Skill-matching false positives (fixture set) | Milestone 6 |
| Which sources return a complete feed (`complete_feed`) | Milestones 2–3 |
| Remaining email template polish | Milestone 7 |
| Schedule keepalive mechanism | Milestone 8 |

## 14. Wingman

Wingman is the owner's application assistant (called the apply helper before 2026-12-23). It is separate from the daily pipeline: it never runs in GitHub Actions, never touches the database, and nothing in §3 depends on it. Design: `docs/superpowers/specs/2026-12-22-apply-helper-design.md` (v1) and `docs/superpowers/specs/2026-12-23-wingman-design.md` (direction after v1).

### 14.1 Scope (v1)

- A bank of the questions application forms most often ask, each with a prepared answer, in the private folder (§14.2).
- A Claude skill, `wingman`, that takes a form's questions as pasted text or a screenshot the owner took, returns the matching prepared answers, and adds a new entry when a question has no answer yet.
- A small collector script that gathers the first set of questions from application forms, once per source (§14.4). It has no source adapter yet.
- A command, `job-digest answer`, that matches pasted questions to the answers file with plain text matching and no model (§14.5). The skill is an optional extra; the command does not need it.

Not in v1: filling forms, logging in, submitting, fetching a page during an application, tailored text per job, tracking applications, and choosing which jobs to apply to. These come later, one at a time, each added here first:

| Step | What | Needs |
|---|---|---|
| 2 | Tailored cover notes and "why us" answers per job | Job text from the digest or review export; `narrative` answers as a base |
| 3 | Tracking applications | A command and a table keyed by `(user_id, profile_id, job_id)`, with a migration |
| 4 | Choosing which jobs to apply to | The existing score and the `verdict` column of `export-review` |
| 5 | Filling forms in the owner's browser; the owner reviews and submits | Its own design added here first, a terms check per host (§14.4), and the rules in §14.6 and §14.7 |

Nothing is ever submitted without the owner's review.

### 14.2 Private folder

`private/` holds the answers file, the collected questions (`private/questions/<source>.yaml`), the CV and later the tracking file. It is gitignored and blocked by the pre-commit hook (SECURITY.md §2.1). `private.example/` holds a neutral example. When the owner runs the skill, the answers enter the Claude session; the repository, logs and CI never see them.

### 14.3 Answers file

`private/answers.yaml` is plain YAML with a list of entries:

| Field | Meaning |
|---|---|
| `id` | Stable key, pattern `^[a-z][a-z0-9-]*$`, unique |
| `question` | Canonical wording |
| `variants` | Other wordings seen on real forms |
| `kind` | `fact`, `choice` or `narrative` (one base answer in v1) |
| `answer` | The prepared answer; not blank |
| `profiles` | Optional answers per profile id that replace `answer` for that profile |
| `seen_on` | Sources where the question appeared |

A load error names the entry id and never echoes an answer.

### 14.4 Collector

- Run locally by the owner, headed, for one form URL at a time. It refuses to run when `GITHUB_ACTIONS=true`.
- One adapter per source reads only question labels, field types and whether a field is required. It never fills a field, logs in or clicks submit, and the model has no field for a value.
- Guards, in order: the host is on the allowlist (a host joins it only after the ARCHITECTURE §3.3 terms check, recorded below); the site's robots.txt allows the path, and an unreachable or unparsable robots.txt means refuse; the final URL after navigation is still on the allowlist; 2 to 5 seconds of random jitter before the request. Jitter is etiquette, not permission.
- Himalayas is always denied, even if listed: its terms forbid automated tools and its robots.txt disallows `/apply`. For a Himalayas job the owner opens the link and uses the employer's page.
- Logs carry counts only. Tests use sanitized fixture HTML and make no live requests.

### 14.5 Answer command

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

Terms findings per source are recorded here when each adapter is added.

- **Himalayas (2026-12-22):** denied. Its terms forbid automated tools and its robots.txt disallows `/apply`.
- **We Work Remotely (2026-12-22):** no collector adapter. Its robots.txt allows job pages but disallows `/job-seekers/account/`. The "Apply now" button on a listing leads to `/job-seekers/account/register`, an account sign-up page on that disallowed path, and the collector never logs in. No application form is reachable. A keyword scan of the terms page for scraping, crawling and automation found no prohibition, but the page was not read in full.

### 14.6 Form filling (step 5; not built, rules fixed now)

Filling is a later increment. It needs its own design added to this section first. Which sites it covers is decided then; no site, LinkedIn included, is committed to here. The rules below hold for any design.

**Where and how it runs**
- Each host passes the ARCHITECTURE §3.3 terms check and the robots.txt check (§14.4) first. Terms that forbid automation mean no filling on that host.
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
  - This applies from v1, to `job-digest answer` and the skill too.
  - Such a question is never `MATCH`. It is shown as `UNSURE` with the note "needs your decision".
  - The word list is a constant in the code, like the `choice` guard in §14.5.
- **Trust.** An answer may carry an optional `trust` of `high`, `medium` or `low`.
  - Only `high` may be typed without asking.
  - `medium`, `low` and a missing `trust` ask first.
- **Dry run first.** The default run reads the form, matches and writes a report, and types nothing. Typing needs an explicit `--live`.
- **Unknown questions.** Wingman pauses on each one. The owner answers in the browser and presses ENTER in the terminal. The question goes to `unmatched.yaml`.

**Limits and evidence**
- A daily cap on filled applications, set in config.
- Screenshots on error, DOM dumps and match traces (top three candidates, their scores, and the gap between the first two) are written only under `private/`, with a retention period.
- Logs carry counts only (AGENTS rule 7).

**Out of scope, always**
- Solving CAPTCHAs.
- Hiding browser automation flags or spoofing a fingerprint.
- Attaching to the owner's everyday browser profile.

### 14.7 Humanizer module (step 5)

A separate module, `job_digest.wingman.humanizer`, so it can later move out of Wingman unchanged.

- It is a pure timing policy. It imports no Playwright and nothing from the rest of `job_digest`; a test checks the import boundary. The caller applies the timings.
- It decides: delay per keystroke, characters per burst, thinking pauses, an occasional typo that is backspaced and retyped, delay between fields, and delay between jobs.
- It is seedable. Named profiles `careful`, `normal` and `fast` are versioned (for example `normal@v1`). The profile version and seed are stored with each job's private record, so a run can be replayed.
- Starting values, to be tuned by use: keystroke delay log-normal with a median near 110 ms; bursts of 3 to 10 characters; thinking pauses on about 5% of bursts; typos on 1 to 2% of characters; 0.5 to 1.0 s between fields.
- Its purpose is pacing and a typing rhythm the owner can follow while reviewing. It does not replace the terms check, the robots.txt check, blocker handling or the owner's submit (§14.6), and it is not used to hide automation. The 2 to 5 second request jitter in §14.4 is separate and stays in the collector.

### 14.8 Deferred and rejected

**Deferred (each needs a spec section first)**
- **Embedding matching.** Only if `unmatched.yaml` shows real misses of the plain-text matcher. It would sit behind an optional dependency group, use a small local model (never SentenceTransformers, because of its size), and have thresholds tuned on a labelled set of the owner's questions.
- **Dashboard.** A local Streamlit dashboard for editing answers, triaging `unmatched.yaml` and viewing runs. Until then answers are edited in the YAML file.
- **Persistent login profile** for the fill stage.
- **Which sites to fill first**, including LinkedIn Easy Apply (§14.6).
- **Tailored text, tracking, job choice** (steps 2 to 4 in §14.1).
- **Comment-safe YAML writes** (`ruamel.yaml`), only if Wingman starts editing the answers file.

**Rejected**
- A GitHub repository as storage for answers, logs or screenshots (AGENTS rule 5).
- Cloud-hosted or headless browsers.
- Queue and state files for applications; step 3 uses the database.
- Mouse-path "stealth", automation-flag hiding and attaching to the real browser profile (§14.6).
- A command named `submit`; the owner submits in the browser.

**Repository.** Wingman stays in this repository for now. It is a subpackage with optional dependency groups, the answers file is plain YAML, and the humanizer has an import boundary (§14.7), so a split is cheap. A split is considered only if site-specific filling or a larger humanizer is built.
