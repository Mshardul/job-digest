---
role: truth
created: 2026-11-16
last_updated: 2026-12-29
note: Structure, configuration and deployment. For the file-by-file layout, read the repository.
---

# Job Digest — Architecture

How Job Digest is structured, configured and deployed. What it does is defined in [SPEC.md](SPEC.md); privacy guards are in [SECURITY.md](SECURITY.md).

---

## 1. Principles

- **Free to run.** Every component fits a free tier: GitHub Actions, Neon Postgres, Gmail SMTP.
- **Nothing personal in the repository.** No credentials, no job listings, no preferences. The repository is public; each person runs their own fork with their own secrets.
- **Swappable edges.** Sources, storage, notifiers and renderers sit behind small interfaces, so a fork can replace one without touching the pipeline.
- **The repository ships what it is built with.** Other adapters are documented, not bundled.

## 2. Deployment model

```
Public repo (code only)
   │ fork
   ▼
Your fork ──► GitHub Actions (daily cron) ──► job boards (public APIs/RSS)
                    │                    ├──► your database (Neon Postgres by default)
                    │                    └──► your SMTP account ──► your inbox
                    └── secrets: the checklist in HOWTO.md (step 9), mirrored by §4 below
```

- Each fork runs fully separately: its own schedule, database, mail account and profile file. No data is shared between forks. One fork may keep several profiles; each enabled profile gets its own email to `NOTIFY_TO`.
- Workflow logs on a public repository are public, so the code never prints profile values, job lists or email addresses (see SECURITY.md).
- GitHub disables scheduled workflows on new forks, and on public repositories after 60 days without activity. The HOWTO covers enabling the workflow after forking. There is no keepalive workflow; a fork re-enables the schedule by hand if emails stop.
- The schedule is a cron line in `.github/workflows/digest.yml` (`15 2 * * *`, i.e. 02:15 UTC). A fork changes the time by editing that one line.

## 3. Ports and adapters

The pipeline depends only on four interfaces, defined as Python `Protocol`s. Concrete adapters are registered in an in-repo registry and chosen by configuration.

| Port | Responsibility | Adapters in this repo |
|---|---|---|
| `Source` | Fetch raw listings and map them to the common job shape | `himalayas`, `wwr` |
| `Storage` | Persist jobs, evaluations, sent history, runs and tracker records | `sqlalchemy` (SQLite locally, Postgres on Neon in production) |
| `Notifier` | Deliver a rendered message to one recipient | `smtp` |
| `Renderer` | Turn a selection into an email body | `compact` |

**Local app.** `job-digest web` is one loopback server and one page, built from a shell, one shared list-and-panel frame and one part per tab (`job_digest/web/`). It routes each request to the Wingman or the tracker code, which stay apart: Wingman has no database access and the tracker never reads answers. Only `wingman/writer.py` writes the answers file.

### 3.1 Required environment variables

Each adapter declares the environment variables it needs. At startup the run checks them all and stops with a message naming any that are missing, before any work is done.

### 3.2 Adding an adapter

1. Implement the port's `Protocol` in a new module in the matching package (for example `src/job_digest/notifiers/telegram.py`).
2. Declare its required environment variables.
3. Register it in that package's `registry.py`.
4. Add tests with recorded fixtures; no live calls.
5. Select it through configuration.

Adapters used only by a fork stay in that fork.

### 3.3 Before adding a source

Every new job source goes through these steps, in order.

1. **Permission.** Read the site's terms and `robots.txt`. Use the source only in ways they allow.
2. **Feed first.** Use an API or RSS feed when there is one.
3. **Trial call.** Count how often each job field is filled, and record the findings in SPEC §4.1.
4. **Gaps.** Fill missing fields from the description, with text rules first and a free LLM only if rules are not enough.
5. **Page scraping.** Only if the terms allow it, and only for fields still missing. Keep two scripts: one that maps the page structure, rerun when the site changes, and one that collects the fields.
6. **Build.** Adapter, made-up sample fixtures, tests, and the SPEC update.

## 4. Configuration

Configuration is split three ways by sensitivity.

| Kind | Contents | Where it lives | In the repository |
|---|---|---|---|
| **Credentials** | `DATABASE_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `NOTIFY_TO`, `ALERT_TO` | GitHub Secrets; local `.env` | `.env.example` with placeholders |
| **Personal profile** | Shared settings (`user_id`, timezone, eligible regions, primary languages, shared exclusions, optional shared `min_fit` and `scoring`) plus a `profiles:` list. Each profile has `id`, `name`, `enabled`, its own `profile_version`, role tiers, skills, and optional overrides | `JOB_DIGEST_PROFILE` secret (YAML); local `profile.yaml` | `profile.example.yaml` with neutral sample values |
| **Settings** | Enabled sources and queries, page cap, recent-bucket days, `db.warmup_on_start`, `alerts.enabled`, `alerts.silent_runs` | Defaults in code | Yes; each overridable by environment variable |

Notes:

- The secrets checklist in HOWTO.md (step 9) is the list of every secret a fork must set. When a credential is added here, it is added there, to `.env.example` and to the `env` block of `digest.yml` in the same pull request; a test checks the last two against each other.
- A real profile never appears in the repository, not even as the example. Docs and the spec describe how the profile works and use neutral sample values; anything private lives in the profile secret.
- A GitHub secret cannot be read back once saved, so keep a local copy of `profile.yaml`.
- One secret holds every profile. `job-digest validate-profile` checks every profile locally, and runs as the first step of every workflow. `run` sends only profiles with `enabled: true`; `dry-run` evaluates every profile unless `--profile <id>` is given.
- Local commands load `.env` when it exists, and use `profile.yaml` when that file exists. GitHub Actions uses secrets only. A shell value wins over `.env`. Make targets are listed in [SPEC.md](SPEC.md#12-commands); logic longer than a line lives in `scripts/make/`. The Postgres tests run against a throwaway Docker database. Those tests drop every table and refuse a database whose name does not end in `_test`.
- Profile merge rules, ids and the `enabled` flag are defined in SPEC §2.4.
- Settings overrides use the `JOB_DIGEST_` prefix (for example `JOB_DIGEST_RECENT_DAYS`, `JOB_DIGEST_ALERTS_ENABLED`, `JOB_DIGEST_DB_WARMUP_ON_START`).

## 5. Storage

- **SQLAlchemy** for all database access, with portable column types (JSON for lists) and no dialect-specific SQL, so the same code runs on any SQLAlchemy-supported database. Jobs are shared across profiles. Evaluations and sent history are keyed by `(user_id, profile_id, job_id)`. Jobs are upserted in batches; a failed batch is retried row by row so one rejected value cannot roll back the page.
- **Alembic** migrations are applied only on an explicit upgrade call, never by opening a store; SPEC lists the commands that make it. A failed migration stops the run and raises an alert.
- **`DATABASE_URL`** selects the database by its URL scheme. Wingman's fill command uses its own `WINGMAN_DATABASE_URL` (the same value today), set only on the owner's machine, so the two can differ later.
- **Default production database: Neon Postgres** (free plan, no time limit, no card; the compute scales to zero after 5 minutes idle, which the connection retry below covers). Local development and tests use a plain SQLite file. Driver: `psycopg` (v3); URL form `postgresql+psycopg://...`.
- **Tested combinations:** SQLite and Postgres (CI runs the storage tests against a Postgres service container). Other databases are supported in principle; a fork that uses one adds and runs its own tests.
- **Connection resilience:**
  - The first connection always retries a few times with short backoff.
  - `db.warmup_on_start` (off by default) additionally runs `SELECT 1` with retries before the pipeline starts, for providers with slow cold starts.
  - A database paused by its provider is not handled; it has to be resumed from the provider's dashboard. The daily run's own activity keeps free databases from pausing while the schedule is alive.

## 6. Email delivery

- **v1 notifier: generic SMTP.** Tested with Gmail: `smtp.gmail.com`, port 587 with STARTTLS, using a Google app password (requires 2-Step Verification). A simple setup sends from your own address to your own address. Each enabled profile produces its own message; the subject is tagged with the profile name (SPEC §9.3).
- **First-run deliverability:** the first emails may land in spam; mark them "Not spam" once.

## 7. Time

All timestamps are stored in UTC. Conversion to the profile's timezone happens only when rendering.

## 8. Tooling

| Concern | Tool |
|---|---|
| Language | Python 3.12 |
| Packaging and environments | uv |
| Lint and format | ruff |
| Types | mypy |
| Tests | pytest, with recorded HTTP fixtures |
| HTTP | httpx |
| RSS | feedparser |
| Models and config validation | pydantic |
| Database | SQLAlchemy, Alembic |
| Hooks | pre-commit |
| CI and scheduling | GitHub Actions |

## 9. Workflows

| Workflow | Trigger | Does |
|---|---|---|
| `ci.yml` | Push, pull request | pre-commit hooks and gitleaks over full history; ruff format and lint, mypy, pytest (SQLite + Postgres service container) |
| `digest.yml` | Daily cron, manual dispatch | `validate-profile`, then `job-digest run` |

All workflows use minimal permissions and pin third-party Actions to commit SHAs. Pull requests from forks never receive secrets.

## 10. Releases

Releases are tagged, and `CHANGELOG.md` lists what changed in each, so fork owners know when and why to sync.
