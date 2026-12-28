---
role: truth
created: 2026-11-16
last_updated: 2026-12-28
note: Front page. Details live in docs/; this file points to them.
---

# Job Digest

Job Digest reads public remote-job boards every morning, filters out what you can't or wouldn't apply to, scores the rest against your skills, and emails you up to ten of the best new jobs per profile, each linked straight to its apply page. One person can keep several searches (for example backend lead and engineering manager) in one profile file; each enabled search gets its own email.

- **Remote only**, filtered to the regions you can work from.
- **Never repeats** a job it has already sent to that profile.
- **Free to run**: GitHub Actions, a free Neon Postgres database and your own email account.
- **Private by design**: the repository holds code only. Your credentials, profile and job history live in your own secrets and database.

> **Status:** in use. The documents in `docs/` describe the target system; open work is in [docs/PLAN.md](docs/PLAN.md).

---

## How it works

```
Himalayas ┐
Jobicy    ├─► normalize ─► dedupe ─► gates ─► score ─► select top 10 ─► email
RemoteOK  │                                                      │
WWR       ┘                         every job stored ◄───────────┘
```

1. **Fetch** recent listings from Himalayas, Jobicy, RemoteOK and We Work Remotely.
2. **Normalize** them into one shape: title, company, regions, pay with period, seniority, apply link.
3. **Deduplicate**: the same company and title on two boards is one job.
4. **Gate**, once per profile: drop jobs that aren't remote, aren't open to your regions, are the wrong role or level, are older than 30 days, are closed, or were already sent to that profile.
5. **Score** 0–100: role fit (40), skills fit (40) and completeness, meaning region known and pay listed (20). Jobs whose role-plus-skills fit is below that profile's `min_fit` are dropped.
6. **Select** up to ten per profile, newest week first, and email each enabled profile.

Every fetched job is stored with its status and score, so you can always see why a job was or wasn't sent. Full details are in [docs/SPEC.md](docs/SPEC.md), and diagrams are in [docs/HLD.md](docs/HLD.md).

A digest entry looks like this:

```
Staff Backend Engineer — Acme · 72
Full-time · Staff · Worldwide · $150–180k/yr · 1d ago · via Himalayas
Python, Go, AWS
```

---

## Run your own copy

Job Digest is meant to be forked: each person runs their own fork with their own credentials and profile file. Nothing is shared between forks. The step-by-step guide, with the output to expect at each step, the secrets checklist, tuning, upkeep and a troubleshooting table, is in [docs/HOWTO.md](docs/HOWTO.md).

Configuration is split by sensitivity: credentials in GitHub Secrets or a local `.env`, your profile in the `JOB_DIGEST_PROFILE` secret or a local `profile.yaml`, and settings as defaults in code. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#4-configuration).

Private files (`.env`, `profile.yaml`, databases, `review/*.csv` and everything under `private/`) are never committed; see [docs/SECURITY.md](docs/SECURITY.md).

The commands are listed in [docs/SPEC.md §12](docs/SPEC.md#12-commands). Sources, storage, notifiers and renderers are adapters behind small interfaces; adding one is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#32-adding-an-adapter).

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
| `JOB_DIGEST_HIMALAYAS_ENABLED=false`, `JOB_DIGEST_JOBICY_ENABLED=false`, `JOB_DIGEST_REMOTEOK_ENABLED=false`, `JOB_DIGEST_WWR_ENABLED=false` | turn a source off |
| `JOB_DIGEST_MAX_PAGES_PER_QUERY=1` | fetch fewer Himalayas pages |
| `JOB_DIGEST_TOP_N=3` | shorter emails |

Tests never call live APIs; they use recorded fixtures in `tests/fixtures/`. AI coding agents follow [AGENTS.md](AGENTS.md).

## Data sources

Listings come from [Himalayas](https://himalayas.app), [Jobicy](https://jobicy.com), [RemoteOK](https://remoteok.com) and [We Work Remotely](https://weworkremotely.com). Each job in the email credits its source and keeps a link to the original listing.

## License

[MIT](LICENSE)
