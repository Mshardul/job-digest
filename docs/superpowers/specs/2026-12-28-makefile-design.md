---
role: plan
status: done
created: 2026-12-28
last_updated: 2026-12-28
---

# Make targets

## Why

Several commands have no make target, some names are unclear, nothing explains them, and a mistyped target can send real email. The owner and anyone running a fork should find every routine action in `make`.

## Goals

- One target for each routine app, developer and usage action.
- `make` alone explains every target.
- Actions that send email or replace a secret cannot happen by accident.

## Not goals

- No change to `job-digest` commands or to the GitHub workflows.
- No targets for `answer`, `fill`, `fill-stats`, cache cleaning, migrations, doc checks, bulk secret upload or code update.
- No aliases for renamed targets.

## Approaches

1. All logic inside one `Makefile`. One file, but shell inside make is hard to read and test.
2. Several included `.mk` files. Shorter files, same inline shell.
3. **Chosen:** one lean `Makefile`, with longer logic as shell scripts under `scripts/make/`.

## Targets

`make` with no target runs `help`.

| Group | Target | Does | Arguments |
|---|---|---|---|
| Pipeline | `validate` | Check profile and local config | |
| Pipeline | `fetch` | Download listings and store them | `PROFILE` |
| Pipeline | `preview` | Print emails from stored jobs, send nothing | `PROFILE` |
| Pipeline | `preview-fresh` | `validate`, `fetch`, `preview` (was `dry-run`) | `PROFILE` |
| Pipeline | `send` | Send real email from stored jobs. Confirms | |
| Pipeline | `daily` | `validate`, fetch enabled, send. Confirms (was `run`) | |
| Inspect | `explain` | One job's status and score | `JOB` (required), `PROFILE` |
| Inspect | `funnel` | Counts per stage over recent runs | `RUNS` |
| Tuning | `export-review` | Write review CSV (was `review`) | |
| Tuning | `feedback` | Good and bad verdict counts | `PROFILE` |
| Tuning | `queries` | Which queries bring no good job | `RUNS` |
| Pages | `tracker` | Job tracker page | `PORT` |
| Pages | `wingman` | Wingman page | `PORT` |
| Setup | `init` | Create `.env` and `profile.yaml` from the examples | |
| Setup | `doctor` | Report what is installed and present | |
| Setup | `setup` | Install dependencies and pre-commit hooks | |
| GitHub | `push-profile` | Validate, then set the `JOB_DIGEST_PROFILE` secret. Confirms | |
| GitHub | `trigger` | Start the digest workflow, which sends email. Confirms | |
| GitHub | `logs` | Show the latest digest run | |
| Code | `format` | Format the code | |
| Code | `lint` | Format check and lint, no changes | |
| Code | `typecheck` | mypy on `src` | |
| Code | `check` | `lint`, `typecheck`, `test`, pre-commit on all files | |
| Tests | `test` | All tests with a throwaway Postgres | |
| Tests | `test-fast` | Tests without Docker; Postgres tests skipped | |
| Tests | `test-db` | Start the test database | |
| Tests | `test-db-stop` | Remove the test database | |

## Behavior

- **Help:** built from a `##` comment on each target and grouped as above, so a target and its text cannot drift apart.
- **Confirmation:** `send`, `daily`, `trigger` and `push-profile` say what will happen and ask the user to type the target name. Anything else, or no terminal, aborts with a non-zero exit. There is no bypass. `daily` asks once, before fetching.
- **`daily`:** as `run` today, a partial fetch still sends, then exits non-zero.
- **`init`:** never overwrites an existing file. New files are readable by the owner only.
- **`doctor`:** checks `git`, `uv`, `docker`, `gh` and its login, `.env`, `profile.yaml` and `private/answers.yaml`. It reports presence only and reads no private file. It exits non-zero only when `uv`, `.env` or `profile.yaml` is missing.
- **GitHub targets:** they act on the repository named by the `origin` remote, so a fork never touches the upstream repository. The confirmation names that repository.

## Proposed by the builder, for the owner to check

- Add `pre-commit` to the dev dependency group. It is not a project dependency today, so `uv run pre-commit` works only where it is installed some other way.
- `setup` uses `uv sync --inexact`, so it does not uninstall the optional Wingman browser packages.
- Scripts: `help`, `confirm`, `daily`, `init`, `doctor`, `push-profile` and `test-db`. One-line targets stay in the `Makefile`.

## Tests

The scripts run in a temporary directory with stand-ins for `uv`, `gh` and `docker`. Cover: confirmation refusal and no terminal, `init` not overwriting, `doctor` exit codes, `push-profile` not uploading after a failed validation, and `daily` exit status.

## Documents to update in the same change

SPEC §12 first (the command table, including the missing `export-review` target), then ARCHITECTURE §4, HLD, HOWTO, README and CHANGELOG. DECISIONS gets one entry for confirmation before irreversible actions.
