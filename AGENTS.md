# Instructions for coding agents

This file is read by AI coding agents (Claude Code via `CLAUDE.md`, Cursor, and others) working on Job Digest.

## Sources of truth

- **What to build:** [docs/SPEC.md](docs/SPEC.md); for Wingman, [docs/WINGMAN.md](docs/WINGMAN.md)
- **How it is structured:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Privacy guards:** [docs/SECURITY.md](docs/SECURITY.md)
- **What is still to do:** [docs/PLAN.md](docs/PLAN.md)
- **Why decisions were made:** [docs/DECISIONS.md](docs/DECISIONS.md)
- **Measured database size over time:** [docs/BENCHMARKS.md](docs/BENCHMARKS.md)

Task-level implementation plans may live under `docs/superpowers/`. They do not override SPEC, WINGMAN, ARCHITECTURE, SECURITY or PLAN. If a plan and the spec disagree, the spec wins; propose the spec change first.

Read the relevant sections before writing code. If code and spec disagree, the spec wins: report the mismatch, because the code is the likely mistake. Never change the spec to fit the code.

## Rules

1. **Work from the spec.** Do not add features, sources, settings or dependencies the spec does not call for; if a feature is wanted, add it to the spec first.
2. **Ask before deviating.** If the spec is unclear, wrong, or impossible to follow, stop and ask the user. Do not guess and do not silently work around it. Once a change is agreed, update the spec in the same pull request.
3. **Ship in small working increments.** Each PR is a thin slice that runs end to end. Update SPEC in the same PR as the behavior it changes. Delete finished items from PLAN; never record status in it. Describe in the PR what the user should review.
4. **No live API calls in tests.** Tests use recorded fixtures under `tests/fixtures/`. Trial calls against real APIs (for example the AND/OR checks) are done manually and their findings written into SPEC §4.1 and the commit or PR notes.
5. **Never commit private data.** No `.env`, `profile.yaml`, anything under `private/`, database files, real job listings, or real email addresses. Fixtures are sanitized. Example files use neutral sample values, never a real profile.
6. **Never read private files.** Follow [docs/SECURITY.md](docs/SECURITY.md) §1.1. If a command needs a secret, tell the user which variable to set and stop. Never create or change `profile.yaml`: suggest changes and let the user make them.
7. **Never log content.** Logs carry counts only. All logging goes through the masking filter. Commands that print job content must refuse to run in GitHub Actions.
8. **Keep it free.** No dependency or service that needs payment.
9. **Keep ports clean.** The pipeline depends only on the `Source`, `Storage`, `Notifier` and `Renderer` protocols. Fetch each distinct source query once per run; evaluate, select and send once per enabled profile. Database code stays portable: no dialect-specific SQL; schema changes go through Alembic migrations. Evaluations and sent history are keyed by `(user_id, profile_id, job_id)`.
10. **Store UTC.** Convert to the profile's timezone only when rendering.

## Before opening a pull request

Run the checks listed under Development in [README.md](README.md). All must pass.

## Conventions

- Python 3.12, type hints everywhere, mypy clean.
- pydantic models for configuration and normalized jobs.
- httpx for HTTP, feedparser for RSS.
- Tests mirror the source layout under `tests/unit/`; database and Postgres tests live under `tests/integration/`.
- Comments say why, not what, and stay short. No references to plans, tickets, milestones or doc sections.

## Documentation

- Each fact has one home. SPEC and WINGMAN state agreed behavior in the present tense, with no dates, milestones or status. ARCHITECTURE has no file tree. PLAN holds only open work. HLD holds diagrams only. HOWTO holds operator steps only.
- Every document starts with a metadata block: `role` (`truth` or `plan`), `created` and `last_updated`; a plan also has `status` (`open`, `dropped`, `accepted`, `done` or `archive`). Update `last_updated` in the same commit as the change. `scripts/check_docs.py` enforces this.
- Record a decision in [docs/DECISIONS.md](docs/DECISIONS.md): the decision in at most 10 words, and the reason in one paragraph of at most 30 words. Never edit an entry; add a new one. Only architecture, technology, product-scope or safety decisions qualify; tuning values and internal design do not.
