# Pipeline review fixes — design

Agreed on 2026-12-20 after a fetch-to-email review of the working tree. SPEC.md still wins if this note and the spec disagree; this increment updates SPEC where the review found the spec already required the behaviour.

## Intent

The daily pipeline already fetches, stores, scores and emails. The review found privacy leaks, wrong emails after skip-rescore, a candidate set that can widen after fallback evaluation, a repeat-send window after SMTP, silent Himalayas query failures, and resume that `preview`/`send` can clear. Fix those, plus the smaller correctness and operational gaps from the same review, without rewriting the pipeline.

## Goals

- No credential or profile id in GitHub Actions output.
- A reused evaluation still renders matched skills.
- Only fetch writes `profile_job_matches`. Fallback evaluation stays read-only.
- After a successful send, the next run does not mail the same job to that profile.
- A Himalayas query that fails after retries marks the fetch incomplete, marks the run partial, appears on the email footer, and exits non-zero. Emails still go out from jobs already stored.
- Resume looks at the latest run that actually fetched.
- Gates, listing hygiene, run summary, SMTP timeout, and the small cleanups from the review.

## Non-goals

- No new sources, notifiers, or commands.
- No rewrite of scoring, selection, or storage adapters.
- Fetch does not delete older profile-job links. A job found earlier stays a candidate while it is inside 30 days.
- `job-digest run` stays one process. `make run` stays `fetch --enabled` then `send`, except that a partial fetch does not skip `send`.

## Constraints

- Spec, architecture, security and plan stay the source of truth and are updated in the same change.
- Logs stay counts-only. Content commands still refuse to run in Actions.
- Database code stays portable. Schema changes go through Alembic.
- Tests use fixtures. No live Himalayas or SMTP calls.
- Keep the stack free.

## Approaches

1. Patch each finding in place on the current pipeline, CLI, storage and adapters. Chosen: smallest spec-compatible change, matches the review.
2. Replace skip-rescore and candidate selection with a new evaluation service. Rejected: rewrite, out of scope.
3. Make send and sent-history one database transaction that includes SMTP. Rejected: SMTP cannot join the transaction; option A below is enough.

## Agreed decisions

- Repeat prevention is option A: after SMTP accepts the mail, write sent history immediately and idempotently, stamp the real `run_id`, and treat evaluation status `sent` as already sent. A crash in the split second after SMTP and before any write can still theoretically repeat. Once either record exists, the next run does not resend.
- A failed query still allows emails from stored jobs; the process exits non-zero.
- `make run` still runs `send` after a partial fetch, then exits non-zero.
- `preview` and `send` read the latest fetch run. If that fetch had a source failure, the email gets the same footer (`Himalayas was unavailable today.`).
- Worldwide jobs pass only when the profile lists a worldwide region. Unknown or empty regions still pass.
- `validate-profile` may print profile ids locally. In Actions it prints counts and generic messages only.

## Design

### Privacy

`cli.py` wraps migrate and store open the same way as the pipeline: log the exception class, exit 1, never print the connection string. `validate-profile` hides profile ids and other profile detail when `GITHUB_ACTIONS=true`. Alembic uses the application log handlers so migrate lines pass through the masking filter. `alembic.ini` is resolved from the repository root, not the process cwd.

### Evaluation

Skip-rescore copies stored `matched_skills` and `score_breakdown` into the score used for selection and rendering.

`mark_profile_job_evaluated` updates an existing match row only. It does not insert. Fetch remains the only insert path, via `link_profile_jobs`. If a profile has no links, evaluation still falls back to every stored job in the 30-day window, and still writes `job_evaluations`.

Skip-rescore loads that profile’s match rows and evaluations for the candidate ids in batch, then writes fingerprints in one batch with the evaluations.

### Repeat prevention

After `notifier.send` returns, write all `sent_history` rows for that profile in one batch. Insert is idempotent on `(user_id, profile_id, job_id)`. Then mark evaluations `sent`. Selection and gates treat a job as already sent if it is in `sent_history` or its stored evaluation status is `sent`.

### Fetch health and resume

Himalayas still continues after a failed query. The pipeline treats `failed_queries > 0` as a source failure for `fetch_complete`, run outcome, email footer and process exit code.

`fetch_complete` is written only by commands that fetch. Resume reads the latest run whose funnel records that a fetch was attempted, not merely the latest run of any command.

`make run` runs `send` even when `fetch --enabled` exits non-zero, then exits non-zero if either step failed. `preview` and `send` load the latest fetch run and, when that run recorded a source failure, pass the display source name into the renderer footer.

### Gates, scoring, listings

`is_region_eligible` uses the profile’s `eligible_regions` only, plus the existing unknown-region keep. Worldwide aliases on the job still match a profile that listed Worldwide, Anywhere, or equivalent.

A skill gets factor 0.25 only when that skill’s match sits inside a nice-to-have, bonus or preferred span.

Himalayas skips a listing with a blank `guid` or a missing or non-numeric `pubDate`, and counts the skip.

CLI `--profile` fails if any requested id is missing. Profile timezone must be a valid IANA zone. The email footer uses the display source name (`Himalayas`).

### Operations and cleanups

The run row stores HTTP status counts, duration, exclusions by gate, status counts, and a real `ended_at`. SMTP uses a timeout. `pyyaml` becomes a runtime dependency. Job batch lookup keys on `(source, source_job_id)`.

Also: build per-profile query lists once; load known source ids once per fetch; close the HTTP client; resolve regions once per job per run; drop unused `max_age_days` from `get_jobs_for_evaluation`; quote Makefile `PROFILE`; missing subcommand exits 2; tests for skip-rescore skills, failed queries, resume after preview, fallback not writing links, and sent-status repeat prevention.

## Spec updates

Update SPEC.md for: Actions-safe `validate-profile` output; evaluation not inserting match rows; sent status as already sent; failed queries as incomplete fetch; resume ignoring non-fetch runs; worldwide eligibility following the profile list; nice-to-have span matching; skip blank guid and missing pubDate.

## Builder’s calls

Exact helper names, batch query shapes, SMTP timeout value (30 seconds unless a test needs otherwise), and nice-to-have span detection details that still satisfy “the match sits in that span.”
