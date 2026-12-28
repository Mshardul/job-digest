---
role: truth
created: 2026-12-23
last_updated: 2026-12-29
note: Append-only log of decisions. New entries go at the bottom.
---

# Decisions

One entry per decision. Not a changelog: what the system does now lives in [SPEC.md](SPEC.md), and open work lives in [PLAN.md](PLAN.md).

**Format**

- Heading: `## YYYY-MM-DD — <decision>`. The decision is at most 10 words (15 is the hard limit).
- Body: one paragraph that gives the why, at most 30 words (50 is the hard limit).
- An entry is never edited. To change a decision, add a new entry that says so.

## 2026-12-23 — No keepalive workflow

The owner re-enables the schedule by hand if it stops. A keepalive adds a workflow to maintain for a rare event.

## 2026-12-23 — No retention job for now

Neon's free tier lasts about 16 months at roughly 1 MB of growth per daily run. Revisit when the size query shows faster growth.

## 2026-12-23 — Dedupe merge and dupes report first; closed detection last

Measuring near-duplicates before changing rules avoids false merges. Jobicy and RemoteOK wait for the merge so one job does not arrive twice.

## 2026-12-23 — SPEC describes now; PLAN holds only open work

Status and dated notes piled up in SPEC and PLAN. Finished work lives in git history, and the reasons behind decisions live here.

## 2026-12-23 — Every doc carries a metadata block

Role, creation date and last-updated date sit once at the top of each file, so body text needs no dated notes.

## 2026-12-23 — Database size goes to BENCHMARKS.md, not SPEC

Measurements change over time. SPEC describes behavior; a separate log keeps growth comparable across measurements.

## 2026-12-20 — Neon Postgres with `psycopg` in production

Free plan with no time limit and no card. SQLite stays for local runs and tests.

## 2026-12-20 — Several profiles per user; one email each

One person runs distinct searches, such as backend lead and engineering manager. Each needs its own scores, version and sent history.

## 2026-12-23 — Wingman v1 returns answers; filling comes later

Retyping is the biggest pain. Answers alone fix it with no terms risk.

## 2026-12-23 — Wingman stays in this repository for now

The bank, matcher, guards and spec already live here. A split stays cheap through optional dependency groups, plain YAML and an import boundary.

## 2026-12-23 — Keep plain-text matcher; embeddings only on measured misses

No measured miss rate yet. Embedding scores need calibration, and heavy models cost install size.

## 2026-12-23 — Humanizer is its own module, pacing only

It must be able to leave Wingman later. Terms check, robots check, no CAPTCHA solving and owner-submits stay mandatory.

## 2026-12-23 — No Wingman dashboard now

Edit the YAML by hand. No web dependency, and answers stay out of a running server.

## 2026-12-20 — Turso/libSQL set aside for production

Its SQLAlchemy dialect is experimental. Neon Postgres works with the standard driver and the portable code.

## 2026-12-23 — No alert for a single failed source fetch

A single failure is usually temporary, such as rate limiting. The email footer and GitHub's failed-run email already report it, and extra alerts get ignored.

## 2026-12-23 — No sensitive-question guard; owner submits

The owner reviews every form before pressing submit, so a guard adds manual work without adding safety.

## 2026-12-23 — Silent-source alert after three runs, configurable

Small feeds have quiet days, so three runs avoids false alarms. A setting lets a fork tighten it without a code change.

## 2026-12-23 — No choice flip-word guard; owner checks answers

The owner checks every yes/no answer before submitting and stores look-alike questions separately, so the word-list check adds false doubts without adding safety.

## 2026-12-24 — Fill core is host-independent; hosts are adapters

Hosts differ in terms and markup. Keeping site knowledge in adapters lets each host be added or refused after its own terms check, without touching the core.

## 2026-12-24 — Fill login lasts one run, never saved

Keeping the login in memory avoids repeat logins across jobs, while saving nothing to disk means no session token is ever stored.

## 2026-12-24 — The cap flag may only lower the limit

The config file is the one authority on daily volume. A flag that could raise it would let a typo silently send more applications than the owner chose.

## 2026-12-24 — No daily cap on filling

The owner reviews and submits every form, and counts per host and company show volume. A fixed limit adds a setting without adding safety.

## 2026-12-24 — Fill attempts are recorded in the database

Per-host and per-company statistics are plain SQL on stored attempts. Fill uses its own WINGMAN_DATABASE_URL, equal to DATABASE_URL today, so the databases can split later.

## 2026-12-28 — Answer forms in a local page before filling them

Copying prepared answers works on any form without typing into sites or per-site adapters, and each review improves the answers file.

## 2026-12-28 — Read Greenhouse questions through its public job API

The API returns questions and options without login, so no page is scraped and no parser for the hosted page needs maintaining.

## 2026-12-28 — Track sent jobs in a separate local page

Verdicts give real data for tuning scores. A separate command keeps the database away from prepared answers and can later be hosted.

## 2026-12-28 — Add Jobicy and RemoteOK before the dedupe merge

More jobs is the current need; same-run copy skipping covers duplicates until the merge lands.

## 2026-12-28 — Confirm in make before sending or replacing secrets

A mistyped target could email or overwrite a secret, neither reversible. Typing the name stops accidents; the CLI and scheduled workflow stay unattended.

## 2026-12-29 — Mark duplicates in a column, send one per group

One stored definition of the same job serves sending and later features. Nothing is deleted, and each profile still gets a copy it can apply to.

## 2026-12-29 — Inspect commands and stores never migrate

A command that looks read-only must not change the real database, least of all from unmerged branch code.

## 2026-12-29 — One local web app replaces the separate tracker page

Later features need jobs and answers together. The code stays separate, and the database opens only when the Jobs tab is used.

## 2026-12-29 — The web page writes answers.yaml on explicit Save

Hand-editing was slow. Comments survive, the previous file is kept, and an invalid result is refused, so the file remains the contract.
