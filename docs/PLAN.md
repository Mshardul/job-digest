# Job Digest — Implementation Plan

Job Digest is built by an AI coding agent working from [SPEC.md](SPEC.md) and [ARCHITECTURE.md](ARCHITECTURE.md). Work ships in small, working increments that you review before they are committed. The thin slice (v0) comes first; the milestones after it are the roadmap and are pulled in as needed.

---

## Thin slice (v0) — first deployment

**Goal:** a real digest email in your inbox from a scheduled GitHub Actions run, built from Himalayas jobs only, never repeating a job. Everything else in this plan stays on the roadmap and is added in later increments.

**Included**

| Area | v0 |
|---|---|
| Source | Himalayas only, one page per query, default queries from SPEC §4 |
| Storage | SQLAlchemy; SQLite locally, Neon Postgres in production; jobs, evaluations, sent history, runs |
| Gates | remote, region eligible (structured field first, then keywords; unknown is kept), excluded title roles, levels and languages, age ≤ 30 days, never sent before |
| Score | role fit (up to 40) and skills fit (up to 40) with the location factor and saturation; fixed `min_fit` taken from the profile |
| Selection | top 10 by score, newest first on ties, recent bucket first |
| Email | one plain compact list over Gmail SMTP; thin-day and empty-day notes |
| Deploy | `digest.yml` with a daily cron and manual dispatch; secrets from the README checklist |

**Deferred** (stays in scope for v1): the other three sources, cross-source dedupe, closed-job detection, the completeness component and the other-language penalty, score-breakdown commands (`explain`, `funnel`), operator alerts, retention, keepalive, email template polish, calibration.

**Increments** (each one runs, passes the checks in AGENTS.md, and is reviewed by you before it is committed):

1. **Foundations.** Commit the existing skeleton; add the `psycopg` dependency, a Postgres service container in CI and a Postgres storage test; neutral documentation as agreed.
2. **Profile.** A local `profile.yaml` built from your data and checked with `validate-profile`.
3. **Himalayas.** Shared HTTP client (User-Agent, delay, backoff), adapter, normalization, recorded sanitized fixtures; a manual trial call to settle the `q` AND/OR behaviour; jobs stored locally.
4. **Gates and scoring.** The v0 gates, role and skills fit, selection; local `dry-run` prints the would-be email with scores. Tune `min_fit` on real data here.
5. **Email.** Renderer and SMTP notifier; a manual send to your own inbox; sent history recorded so nothing repeats.
6. **Deploy.** `digest.yml`, GitHub secrets, Neon database, one manual workflow run, then the daily schedule.

**Done when:** the scheduled run sends an email to your inbox, the next day's run sends no repeats, and no workflow log shows job content or addresses.

**Risks to watch**
- The Himalayas response shape is unverified until increment 3; the adapter follows what the trial call shows, not the documentation.
- Region parsing will be rough; unknown regions are kept, so the first digests may include jobs you cannot take.
- `min_fit` is uncalibrated at first; expect a noisy first week.
- The first emails may land in spam; GitHub may start the scheduled run late.

---

## Roadmap order (after the thin slice)

```
1 Skeleton ─► 2 Himalayas end-to-end ─┬─► 3 Jobicy, RemoteOK, WWR ─┐
                                      └─► 4 Dedupe/closed ─► 5 Gates ┴─► 6 Scoring ─► 7 Email ─► 8 Automation
```

After milestone 2, milestone 3 can run alongside 4 and 5. After milestone 8, Job Digest runs for a few days for you alone before friends are added.

---

## Milestone 1 — Skeleton

**Done ahead of the milestone** (the repository is public, so the privacy guards came first): `.pre-commit-config.yaml` with gitleaks, private-key detection and the blocked-file hook (`scripts/block_private_files.py`); `ci.yml` with a full-history gitleaks scan and the pre-commit hooks. The rest of the guard list below stays in this milestone.

**Build**
- Repository layout as in the README, `pyproject.toml` managed by uv.
- ruff, mypy, pytest and pre-commit configured; `ci.yml` running all checks.
- Security guards from SECURITY.md: pre-commit hooks (gitleaks, private-key detector, blocked-file hook), CI scans (gitleaks full history, zizmor, pip-audit, CodeQL), Dependabot.
- Port `Protocol`s and registries for sources, storage, notifiers and renderers.
- Settings with code defaults and env overrides; profile model with validation; `job-digest validate-profile`.
- Startup check of each adapter's required environment variables.
- Log masking filter and the leak test.
- SQLAlchemy models (`jobs`, `job_evaluations`, `sent_history`, `runs`) with `user_id`; first Alembic migration; auto-migrate on start; connection retry and `db.warmup_on_start`.
- Storage runs on SQLite locally and Neon Postgres (`psycopg`) in production; CI runs storage tests against SQLite and a Postgres service container.
- `.env.example`, `profile.example.yaml` (neutral values).

**Review:** the schema, above all.

## Milestone 2 — Himalayas end-to-end

**Build**
- Himalayas source adapter with pagination rules, User-Agent, delay and 429 backoff.
- Normalization into the common job shape; recorded fixtures for tests.
- `job-digest run` storing fetched jobs and a `runs` row; a CLI command to inspect stored jobs locally.

**Verify by trial:** AND/OR meaning of multi-word `q`; behaviour of a `country` filter; whether the feed is complete (`complete_feed`, SPEC §5.5). Adjust queries in settings.

**Review:** real rows in a local database — are titles, pay, regions and dates parsed correctly?

## Milestone 3 — Jobicy, RemoteOK, WWR

**Build:** the three remaining source adapters, each with fixtures and tests.

**Verify by trial:** AND/OR meaning of RemoteOK multi-tag filters; which sources return a complete feed.

**Review:** per-source rows and counts.

## Milestone 4 — Dedupe, title normalization, closed detection

**Build**
- Title and company normalization.
- Cross-source dedupe (same normalized company + title), keeping the richest copy and filling `also_on`.
- Marking jobs absent from their source feed as `closed`, for sources with `complete_feed` only (SPEC §5.5).

**Review:** a sample of merged duplicates and closed jobs.

## Milestone 5 — Gates and region parsing

**Build**
- All gates from SPEC §6, each writing its `exclusion_reason`.
- Region parsing: structured fields first, then the description keyword pass; `eligible_regions` from the profile.

**Measure:** the share of jobs left with unknown regions (`–`).

**Review:** excluded jobs grouped by reason; spot-check wrongly dropped or wrongly kept jobs.

## Milestone 6 — Scoring, selection, profile versioning, dry-run

**Build**
- Scoring from SPEC §7: role fit, skills fit with saturation and location factors, completeness, language penalty.
- Skill-matching rules from SPEC §7.3 and the fixture set of known false and true positives.
- Score breakdown, region source and run funnel stored (SPEC §7.6, §10.5); `explain` and `funnel` commands (local only).
- Selection from SPEC §8: recent bucket, fallback to older jobs, `min_fit`, tie-break, top 10, no repeats.
- `profile_version` recorded with every score.
- `job-digest dry-run` printing the would-be email with scores (local only).

**Calibrate:** run dry-runs over several days of stored jobs and set `min_fit` and `skills_saturation`. Add every false positive found to the fixture set. This is the most important review of the build.

## Milestone 7 — Email

**Build**
- SMTP notifier (tested with Gmail and an app password).
- Compact renderer: thin-day note, empty-day email, source-failure footer.
- Operator alerts (`ALERT_TO`, falling back to `NOTIFY_TO`; on by default).

**Decide:** the exact email template (SPEC §9.3) — compare a few variants.

**Verify:** manual sends to your own inbox; check spam placement.

## Milestone 8 — Automation

**Build**
- `digest.yml`: daily cron (default 02:15 UTC), `validate-profile` first, every secret from the README checklist wired in, minimal permissions. A test fails if a variable in `.env.example` is missing from the workflow's `env` block.
- Retention: strip descriptions after ~90 days.
- `keepalive.yml`, after verifying the current keepalive mechanism.
- Silent-source detection (zero jobs for 2–3 runs) feeding alerts.
- README setup steps checked end to end on a fresh fork.

**Verify:** GitHub's failed-workflow notifications reach you.

**Then:** run for a few days for you only, then add friends.

---

## Later (after v1)

- **Notifiers:** Resend (second adapter), Outlook via OAuth.
- **Channels:** WhatsApp, Telegram.
- **Sources:** company ATS boards (Greenhouse, Lever, Ashby).
- **Filtering:** timezone-overlap filtering using the stored `timezone_restriction`.
- **Pay:** pay-based scoring, with currency conversion.
- **Eligibility:** an LLM check for jobs whose regions are unknown.
- **Outreach:** a separate project (browser extension) that drafts cold emails for the job page being viewed. Not part of this repository.
- **Calibration:** a `label <job> good|bad` command to build a labelled set for tuning weights.
- **Liveness:** a pre-send check that the apply link still works, for the selected jobs only.
- **Profile tooling:** generate a profile from a personal facts file; a company-geography preference.
- **Users:** per-user profiles with a UI for editing skills, weights and roles; the configurable newsletter.
- Recheck source terms on redistribution before any public newsletter.
