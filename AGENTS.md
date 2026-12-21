# Instructions for coding agents

This file is read by AI coding agents (Claude Code via `CLAUDE.md`, Cursor, and others) working on Job Digest.

## Sources of truth

- **What to build:** [docs/SPEC.md](docs/SPEC.md)
- **How it is structured:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Privacy guards:** [docs/SECURITY.md](docs/SECURITY.md)
- **What to build next:** [docs/PLAN.md](docs/PLAN.md)

Task-level implementation plans may live under `docs/superpowers/`. They do not override SPEC, ARCHITECTURE, SECURITY or PLAN. If a plan and the spec disagree, the spec wins; propose the spec change first.

Read the relevant sections before writing code. If code and spec disagree, the spec wins.

## Rules

1. **Work from the spec.** Do not add features, sources, settings or dependencies the spec does not call for; if a feature is wanted, add it to the spec first.
2. **Ask before deviating.** If the spec is unclear, wrong, or impossible to follow, stop and ask the user. Do not guess and do not silently work around it. Once a change is agreed, update the spec in the same pull request.
3. **Ship in small working increments.** Each PR is a thin slice that runs end to end; features are added as we go. Update SPEC and PLAN in the same PR as the change, and describe in the PR what the user should review.
4. **No live API calls in tests.** Tests use recorded fixtures under `tests/fixtures/`. Trial calls against real APIs (for example the AND/OR checks) are done manually and their findings written into SPEC §4.1 and the commit or PR notes.
5. **Never commit private data.** No `.env`, `profile.yaml`, anything under `private/`, database files, real job listings, or real email addresses. Fixtures are sanitized. Example files use neutral sample values, never a real profile.
6. **Never read private files.** Do not open, print, grep, summarize, or quote `.env`, `profile.yaml`, anything under `private/`, database files, or GitHub secret values. Do not ask the user to paste a connection string, password, or profile into chat. `.env.example`, `profile.example.yaml` and `private.example/` are the only readable examples. The one exception: the `apply-helper` skill may read `private/answers.yaml` when the user invokes it. If a command needs a secret, tell the user which variable to set and stop.
7. **Never log content.** Logs carry counts only. All logging goes through the masking filter. Commands that print job content must refuse to run in GitHub Actions.
8. **Keep it free.** No dependency or service that needs payment.
9. **Keep ports clean.** The pipeline depends only on the `Source`, `Storage`, `Notifier` and `Renderer` protocols. Fetch each distinct source query once per run; evaluate, select and send once per enabled profile. Database code stays portable: no dialect-specific SQL; schema changes go through Alembic migrations. Evaluations and sent history are keyed by `(user_id, profile_id, job_id)`.
10. **Store UTC.** Convert to the profile's timezone only when rendering.

## Before opening a pull request

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src
uv run pytest
uv run pre-commit run --all-files
```

All must pass.

## Conventions

- Python 3.12, type hints everywhere, mypy clean.
- pydantic models for configuration and normalized jobs.
- httpx for HTTP, feedparser for RSS.
- Tests mirror the source layout under `tests/unit/`; database and Postgres tests live under `tests/integration/`.
