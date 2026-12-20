# Changelog

All notable changes to Job Digest are recorded here, one section per tagged release, so fork owners can see what changed before syncing.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Project documentation: specification, architecture, security guards and implementation plan.
- Spec and plan for several profiles per user: one profile file, one email per enabled profile, evaluations and sent history keyed by profile.
- Storage keys evaluations and sent history by `(user_id, profile_id, job_id)`; Postgres via `psycopg` is tested in CI.
- Himalayas source adapter, shared HTTP client with a 2-second delay, and title/company normalization.
- Region parsing, per-profile gates, role and skills scoring, and top-10 selection.
- Compact email renderer, SMTP notifier, daily pipeline, and `run` / `dry-run` commands.
- Daily `digest.yml` workflow with manual dispatch.
- `jobs.source_job_id` is text so Himalayas listing URLs can be stored.
- Job pages are stored in batches as they arrive. A row that cannot be stored is skipped and reported; the rest of the page is kept.

### Changed
- First deployment (v0) now includes multiple profiles, not a single search.
