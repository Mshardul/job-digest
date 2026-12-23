# Job Digest — Implementation Plan

Job Digest is built by an AI coding agent working from [SPEC.md](SPEC.md) and [ARCHITECTURE.md](ARCHITECTURE.md). Work ships in small, working increments that you review before they are committed. The thin slice (v0) comes first; the milestones after it are the roadmap and are pulled in as needed.

---

## Thin slice (v0) — first deployment

**Goal:** a scheduled GitHub Actions run that fetches Himalayas jobs, filters and scores them per profile, and emails each enabled profile its top ten new matches, never repeating a job for that profile. Everything else in this plan stays on the roadmap and is added in later increments.

**Included**

| Area | v0 |
|---|---|
| Profiles | Shared settings plus a `profiles:` list in one file (SPEC §2.5). Each profile has `id`, `name`, `enabled` and its own `profile_version`. `run` sends only enabled profiles; `dry-run` evaluates all unless `--profile` is given |
| Source | Himalayas only. Each profile searches with the common queries plus its role titles and two skill-role queries (SPEC §4.0). Distinct queries are fetched once per run. A query that fails after retries marks the fetch incomplete |
| Storage | SQLAlchemy; SQLite locally, Neon Postgres in production; jobs, evaluations, sent history, runs. Evaluations and sent history keyed by `(user_id, profile_id, job_id)`. Jobs are stored in page batches; a bad row is skipped and reported, and pages already written survive a later crash |
| Gates | region eligible (structured field first, then keywords; unknown is kept), title matches a role tier, excluded title roles, levels and languages, age ≤ 30 days, never sent to this profile before. Himalayas listings are treated as remote |
| Score | role fit (up to 40) and skills fit (up to 40) with the location factor and saturation; `min_fit` taken from the merged profile. Completeness (region known, pay listed) and the other-language penalty are in; `min_fit` checks `fit`, ranking uses `score` |
| Selection | top 10 by score, newest first on ties, recent bucket first, independently per profile |
| Email | one compact list per enabled profile over Gmail SMTP, subject tagged with the profile name; thin-day and empty-day notes; all to `NOTIFY_TO` |
| Deploy | `digest.yml` with a daily cron and manual dispatch; secrets from the HOWTO checklist; CI and the digest install from `uv.lock` |

**Deferred** (stays in scope for v1): the other three sources, cross-source dedupe, closed-job detection, the remote gate (needed once non-Himalayas sources land), operator alerts, retention, keepalive, remaining email template polish, flagging jobs that appear under several profiles.

**Increments** (each one runs, passes the checks in AGENTS.md, and is reviewed by you before it is committed):

1. **Profiles.** Shared settings plus a `profiles:` list; `validate-profile` checks every profile; a local `profile.yaml` built from your data (not committed); `profile.example.yaml` rewritten with two neutral profiles.
2. **Storage and Postgres.** Rewrite the initial migration so evaluations and sent history are keyed by profile; add `psycopg`, a Postgres service container in CI and a Postgres storage test.
3. **Himalayas.** Shared HTTP client (User-Agent, delay, backoff), adapter, normalization, recorded sanitized fixtures; a manual trial call to settle the `q` AND/OR behaviour, `guid` uniqueness and salary fields; jobs stored locally.
4. **Gates and scoring.** The v0 gates, role and skills fit, selection, independently per profile.
5. **Email and pipeline.** Renderer, SMTP notifier, pipeline and CLI (`run`, `dry-run`); sent history recorded per profile so nothing repeats.
6. **Deploy.** `digest.yml`, GitHub secrets, Neon database, one manual workflow run, then the daily schedule.
7. **Calibrate and go live.** Per-profile Himalayas search (SPEC §4.0) and the role gate; local `dry-run` for every profile; tune `min_fit` and `skills_saturation`; add skill false positives to the fixture set; enable profiles one at a time.

**Done when:** the scheduled run sends one email per enabled profile, the next day's run sends no repeats for those profiles, and no workflow log shows job content or addresses.

**Risks to watch**
- The Himalayas response shape is only partly seen; AND/OR matching is still unverified until increment 3. The adapter follows what the trial call shows, not the documentation. Loose queries would raise volume and noise; gates and `min_fit` are the control.
- Region parsing will be rough; unknown regions are kept, so the first digests may include jobs you cannot take.
- `min_fit` is uncalibrated at first; expect a noisy first week. Profiles go live one at a time so a noisy search does not flood the inbox.
- The first emails may land in spam; GitHub may start the scheduled run late.
- GitHub disables schedules after 60 days without repository activity; keepalive stays on the roadmap and must land before that.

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
- Settings with code defaults and env overrides; profile model with validation; `job-digest validate-profile`. The profile file holds shared settings plus a `profiles:` list (SPEC §2.5).
- Startup check of each adapter's required environment variables.
- Log masking filter and the leak test.
- SQLAlchemy models (`jobs`, `job_evaluations`, `sent_history`, `runs`) with `user_id`; evaluations and sent history also keyed by `profile_id`; first Alembic migration; auto-migrate on start; connection retry and `db.warmup_on_start`.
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

**WWR is built**, ahead of the other two, because on 2026-12-22 it had far more listings open to anywhere (see SPEC §4). It includes skipping cross-source copies (SPEC §5.4).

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
- Score breakdown, region source and run funnel stored (SPEC §7.6, §10.5); `explain` and `funnel` commands (local only; built, 2026-12-23).
- Selection from SPEC §8: recent bucket, fallback to older jobs, `min_fit`, tie-break, top 10, no repeats, independently per profile.
- `profile_id` and `profile_version` recorded with every score.
- `job-digest dry-run` printing each profile's would-be email with scores (local only).

**Calibrate:** run dry-runs over several days of stored jobs and set each profile's `min_fit` and `skills_saturation`. Add every false positive found to the fixture set. This is the most important review of the build.

## Milestone 7 — Email

**Build**
- SMTP notifier (tested with Gmail and an app password).
- Compact renderer: one email per enabled profile, subject tagged with the profile name, thin-day note, empty-day email, source-failure footer.
- Operator alerts (`ALERT_TO`, falling back to `NOTIFY_TO`; on by default).

**Decide:** remaining email template polish (SPEC §9.3). The subject line is already settled.

**Verify:** manual sends to your own inbox; check spam placement.

## Milestone 8 — Automation

**Build**
- `digest.yml`: daily cron (default 02:15 UTC), `validate-profile` first, every secret from the HOWTO checklist wired in, minimal permissions. A test fails if a variable in `.env.example` is missing from the workflow's `env` block.
- Retention: strip descriptions after ~90 days.
- `keepalive.yml`, after verifying the current keepalive mechanism.
- Silent-source detection (zero jobs for 2–3 runs) feeding alerts.
- HOWTO setup steps checked end to end on a fresh fork.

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
- **Wingman** (formerly the apply helper): specified in SPEC §14; v1 is in progress (plan: `docs/superpowers/plans/2026-12-22-apply-helper.md`; direction: `docs/superpowers/specs/2026-12-23-wingman-design.md`). v1 is a bank of common form questions with prepared answers in a gitignored `private/` folder, a Claude skill over it, and a guarded collector for the first question set. Next, in order: the "needs your decision" guard for consent and EEO questions (SPEC §14.6), then the optional `trust` field, then a triage command for `unmatched.yaml`. After that, one step at a time: tailored text, application tracking, job choice, and form filling (SPEC §14.6) with its separate humanizer module (SPEC §14.7). Embeddings and a dashboard are deferred until `unmatched.yaml` shows the need.
- **Outreach:** a separate project (browser extension) that drafts cold emails for the job page being viewed. Not part of this repository.
- **Calibration:** a `label <job> good|bad` command to build a labelled set for tuning weights.
- **Liveness:** a pre-send check that the apply link still works, for the selected jobs only.
- **Profile tooling:** generate a profile from a personal facts file; a company-geography preference; a UI to create and edit profiles.
- **Overlap:** flag jobs that appear under several of a user's profiles, and show which profiles overlap most.
- **Users:** per-user profiles with a UI for editing skills, weights and roles; the configurable newsletter.
- Recheck source terms on redistribution before any public newsletter.
