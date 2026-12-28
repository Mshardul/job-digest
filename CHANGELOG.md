# Changelog

All notable changes to Job Digest are recorded here, one section per tagged release, so fork owners can see what changed before syncing.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `preview` and `dry-run` no longer upgrade the database schema; they stop if it does not match the code. Other commands upgrade it once, not twice.
- `make` lists every target. New targets for inspecting jobs, the local pages, first-time setup, the GitHub workflow and code checks. `send`, `daily`, `trigger` and `push-profile` ask you to type their name first. Renamed: `run` is `daily`, `dry-run` is `preview-fresh`, `review` is `export-review`.
- Project documentation: specification, architecture, security guards and implementation plan.
- Spec and plan for several profiles per user: one profile file, one email per enabled profile, evaluations and sent history keyed by profile.
- Storage keys evaluations and sent history by `(user_id, profile_id, job_id)`; Postgres via `psycopg` is tested in CI.
- Himalayas source adapter, shared HTTP client with a 2-second delay, and title/company normalization.
- Region parsing, per-profile gates, role and skills scoring, and top-10 selection.
- Compact email renderer, SMTP notifier, daily pipeline, and `run` / `dry-run` commands.
- Daily `digest.yml` workflow with manual dispatch.
- CI and the daily digest install the exact versions in `uv.lock`.
- Fixed: titles were cut at any hyphen, so a role title such as `AI-native Backend Engineer` matched every AI job and `Back-End` roles were rejected.
- Himalayas searches filter by the profile's countries; WWR place tags in titles set the region.
- `make review` exports picked and rejected jobs per profile to CSV for tuning the scoring.
- Fixed: re-scoring no longer turns a sent job into an excluded one; `funnel`, `explain` and `export-review` no longer run migrations, and their database errors no longer print the host.
- `job-digest web`: one local app with a side menu. The Jobs tab marks emailed jobs good or bad and follows each application (`job-digest feedback` counts the marks; adds three tables). The Answer form and Match feedback tabs match a form's questions to your prepared answers. A side panel on Jobs shows why a job got its score, or progress and verdict counts when none is selected. The pages fill the window and fit small screens; the jobs table sorts and pages. Saving a status is faster, and a hosted database is woken when the app starts. All four tabs share one layout: a sortable, paged table and a details panel with Prev and Next; several jobs can be updated at once. Answers can be saved to `answers.yaml` from the page, new questions are reviewed on their own tab, and saves report in notifications.
- `make test` runs the Postgres tests locally in a throwaway Docker database; shell variables now win over `.env`.
- We Work Remotely source (Back-End and DevOps feeds); a job listed by two sources is sent once.
- `jobs.source_job_id` is text so Himalayas listing URLs can be stored.
- Job pages are stored in batches as they arrive. A row that cannot be stored is skipped and reported; the rest of the page is kept.
- Evaluation writes are batched, and the run logs count-only progress while profiles are scored.
- Local `make validate`, `make dry-run` and `make run` load `.env` and `profile.yaml` without `source .env`.
- Local make targets can fetch, preview or send separately. `preview` and `send` reuse jobs already stored.
- Each profile evaluates only jobs returned by that profile's searches, and skips a re-score when the profile and job fingerprint are unchanged.
- Pipeline review fixes: Actions-safe startup and validate output, skip-rescore keeps matched skills, fallback evaluation does not write search links, sent status blocks repeats, failed Himalayas queries mark the fetch incomplete, and resume ignores later preview/send runs.
- Himalayas fetch runs up to 3 distinct queries at a time. Each query waits a random 1–2 seconds between its own requests.

### Changed
- First deployment (v0) now includes multiple profiles, not a single search.
- Himalayas search is per profile: common queries plus that profile's role titles and two skill-role queries. A title that matches no role tier is excluded.
