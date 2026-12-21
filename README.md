# Job Digest

Job Digest reads public remote-job boards every morning, filters out what you can't or wouldn't apply to, scores the rest against your skills, and emails you up to ten of the best new jobs per profile, each linked straight to its apply page. One person can keep several searches (for example backend lead and engineering manager) in one profile file; each enabled search gets its own email.

- **Remote only**, filtered to the regions you can work from.
- **Never repeats** a job it has already sent to that profile.
- **Free to run**: GitHub Actions, a free Neon Postgres database and your own email account.
- **Private by design**: the repository holds code only. Your credentials, profile and job history live in your own secrets and database.

> **Status:** in development. The documents in `docs/` describe the target system; the code is built in small working increments, starting with a thin slice, as described in [docs/PLAN.md](docs/PLAN.md).

---

## How it works

```
Himalayas ┐
Jobicy    ├─► normalize ─► dedupe ─► gates ─► score ─► select top 10 ─► email
RemoteOK  │                                                      │
WWR       ┘                         every job stored ◄───────────┘
```

1. **Fetch** recent listings from Himalayas, Jobicy, RemoteOK and We Work Remotely (about nine requests a day).
2. **Normalize** them into one shape: title, company, regions, pay with period, seniority, apply link.
3. **Deduplicate**: the same company and title on two boards is one job.
4. **Gate**, once per profile: drop jobs that aren't remote, aren't open to your regions, are the wrong role or level, are older than 30 days, are closed, or were already sent to that profile.
5. **Score** 0–100: role fit (40), skills fit (40) and completeness, meaning region known and pay listed (20). Jobs whose role-plus-skills fit is below that profile's `min_fit` are dropped.
6. **Select** up to ten per profile, newest week first, and email each enabled profile.

Every fetched job is stored with its status and score, so you can always see why a job was or wasn't sent. Full details are in [docs/SPEC.md](docs/SPEC.md).

A digest entry looks like this:

```
Staff Backend Engineer — Acme · 72
Full-time · Staff · Worldwide · $150–180k/yr · 1d ago · via Himalayas
Python, Go, AWS
```

---

## Repository layout

```
job-digest/
├── docs/                   # SPEC, ARCHITECTURE, SECURITY, PLAN, HOWTO
├── src/job_digest/         # the application (sources, processing, storage, notifiers, renderers)
├── migrations/             # Alembic database migrations
├── tests/                  # unit and integration tests, recorded fixtures
├── scripts/                # pre-commit helpers
├── .github/                # workflows and Dependabot
├── .env.example            # credential placeholders
└── profile.example.yaml    # sample profile with neutral values
```

The codebase grows in small working increments ([docs/PLAN.md](docs/PLAN.md)). The full file-by-file layout is in [docs/ARCHITECTURE.md §11](docs/ARCHITECTURE.md#11-repository-layout).

Files never committed (blocked by `.gitignore` and a pre-commit hook): `.env`, `profile.yaml`, `*.db`, `*.sqlite`, `*.sqlite3`, `review/*.csv` and everything under `private/`.

---

## Run your own copy

Job Digest is meant to be forked: each person runs their own fork with their own credentials and profile file. Nothing is shared between forks. The full step-by-step guide, with the output to expect at each step, the secrets checklist and a troubleshooting table, is in [docs/HOWTO.md](docs/HOWTO.md#1-set-up-your-own-copy-from-scratch).

In short:

1. Fork and clone, then `uv sync` and `uv run pre-commit install`.
2. Create a free Neon Postgres database and a Gmail app password.
3. Copy `profile.example.yaml` to `profile.yaml` and `.env.example` to `.env`, edit them, and run `make validate`.
4. Try it locally with `make dry-run`. Nothing is sent.
5. Add the GitHub secrets (your profile goes in `JOB_DIGEST_PROFILE`), turn on the security settings, enable the workflows, and run **digest** once by hand.

The first digests may land in spam; mark one as "Not spam".

---

## Configuration

Configuration is split by sensitivity:

- **Credentials** (database, SMTP, addresses): GitHub Secrets, or `.env` locally.
- **Profile** (shared settings plus a `profiles:` list of skills, weights, roles, exclusions and minimum score): the `JOB_DIGEST_PROFILE` secret, or `profile.yaml` locally.
- **Settings** (sources and queries, page cap, recent-bucket days, retention, DB warm-up, alerts): defaults in code, each overridable by an environment variable.

Details: [docs/ARCHITECTURE.md §4](docs/ARCHITECTURE.md#4-configuration).

## Commands

| Command | What it does |
|---|---|
| `make validate` | Load local `.env` and `profile.yaml`, then check every profile |
| `make fetch` | Fetch Himalayas and store the pages |
| `make preview` | Evaluate jobs already stored and print emails, without sending |
| `make send` | Evaluate jobs already stored and send emails for enabled profiles |
| `make dry-run` | `validate` + `fetch` + `preview` |
| `make run` | `validate` + fetch enabled profiles + `send` |
| `job-digest run` | Full daily pipeline for every enabled profile |
| `job-digest dry-run [--profile ID ...]` | Fetch, then preview (local only) |
| `job-digest validate-profile` | Checks every profile for errors |
| `job-digest answer [FILE]` | Match application-form questions to your answers file (`private/answers.yaml`), no AI (local only) |

Local `job-digest` commands also load `.env` and prefer `profile.yaml` when those files exist, so you do not need to `source .env`. Quote values in `.env` if they contain `&`.

## Using another database or notifier

Sources, storage, notifiers and renderers are adapters behind small interfaces. This repository ships the ones it is built with: four job boards, SQLAlchemy storage (SQLite and Postgres) and SMTP email.

- **Another database:** storage uses SQLAlchemy with portable types and no dialect-specific SQL, so pointing `DATABASE_URL` at another SQLAlchemy-supported database should work. Only SQLite and Postgres are tested here; add tests in your fork for anything else.
- **Another notifier, source or renderer:** implement the protocol in the matching package, declare its required environment variables, and register it. See [docs/ARCHITECTURE.md §3.2](docs/ARCHITECTURE.md#32-adding-an-adapter).

## Development

```bash
uv sync
uv run pre-commit install
uv run ruff format --check .
uv run ruff check .
uv run mypy src
uv run pytest
uv run pre-commit run --all-files
```

`uv run pytest` skips the Postgres tests. To run everything, start Docker and use:

```bash
make test          # starts a throwaway Postgres container, then runs all tests
make test-db-stop  # removes the container
```

To narrow a local run, set any of these in your shell; they win over `.env`:

| Variable | Effect |
|---|---|
| `DATABASE_URL=sqlite:////tmp/try.db` | use a scratch database instead of the real one |
| `JOB_DIGEST_HIMALAYAS_ENABLED=false`, `JOB_DIGEST_WWR_ENABLED=false` | turn a source off |
| `JOB_DIGEST_MAX_PAGES_PER_QUERY=1` | fetch fewer Himalayas pages |
| `JOB_DIGEST_TOP_N=3` | shorter emails |

`make preview PROFILE=<id>` scores one profile.

`make review` writes `review/<profile>.csv` with the jobs sent, the best ones not sent and a sample of rejected ones. Type your opinion in the `verdict` column to judge the scoring. The files are private and never committed.

Tests never call live APIs; they use recorded fixtures in `tests/fixtures/`. AI coding agents follow [AGENTS.md](AGENTS.md).

## Staying up to date

Releases are tagged and listed in [CHANGELOG.md](CHANGELOG.md). Sync your fork from GitHub's **Sync fork** button.

## Data sources

Listings come from [Himalayas](https://himalayas.app), [Jobicy](https://jobicy.com), [RemoteOK](https://remoteok.com) and [We Work Remotely](https://weworkremotely.com). Each job in the email credits its source and keeps a link to the original listing.

## License

[MIT](LICENSE)
