"""Command-line interface for Job Digest."""

from __future__ import annotations

import argparse
import logging
import os
import random
import re
import secrets
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

import job_digest.notifiers as notifiers
import job_digest.renderers as renderers
import job_digest.sources as sources
import job_digest.storage as storage_pkg
from job_digest.config.env import (
    MissingRequiredEnvVarsError,
    collect_required_env,
    ensure_required_env_vars,
)
from job_digest.config.local_env import load_local_config
from job_digest.config.profile import Profile, load_profiles, validate_profile
from job_digest.config.settings import Settings
from job_digest.local_server import make_server
from job_digest.pipeline import run_pipeline
from job_digest.processing.dupes import format_dupes, format_summary
from job_digest.processing.queries import himalayas_queries
from job_digest.redaction import setup_logging
from job_digest.report import (
    format_explain,
    format_funnel,
    format_job_header,
    format_queries,
)
from job_digest.review import build_rows, write_csv
from job_digest.sources.http import HttpClient, RequestCounter
from job_digest.storage.base import RunRecord
from job_digest.storage.connection import create_engine_with_retry
from job_digest.storage.schema import ensure_schema, schema_is_current
from job_digest.tracker.api import TrackerApi
from job_digest.tracker.feedback import format_feedback
from job_digest.web.app import WebApp
from job_digest.web.tracker_source import LazyTracker, TrackerUnavailable
from job_digest.wingman.answers import AnswersError, load_answers
from job_digest.wingman.matcher import match_question, record_unmatched
from job_digest.wingman.web.api import WingmanApi
from job_digest.wingman.web.inputs import read_input

DEFAULT_ANSWERS_PATH = Path("private") / "answers.yaml"
OUTCOMES = ("match", "unsure", "no_match")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job-digest", description="Job Digest")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("run", help="Fetch, then send for every enabled profile")
    dry_run = subparsers.add_parser(
        "dry-run",
        help="Fetch, then print emails without sending",
    )
    dry_run.add_argument("--profile", action="append", dest="profiles")
    fetch = subparsers.add_parser("fetch", help="Fetch listings and store them")
    fetch.add_argument("--profile", action="append", dest="profiles")
    fetch.add_argument("--enabled", action="store_true")
    preview = subparsers.add_parser(
        "preview",
        help="Evaluate stored jobs and print emails without sending",
    )
    preview.add_argument("--profile", action="append", dest="profiles")
    subparsers.add_parser("send", help="Evaluate stored jobs and send enabled profiles")
    subparsers.add_parser("validate-profile", help="Check the profile for errors")
    subparsers.add_parser(
        "export-review",
        help="Write picked and rejected jobs to review/<profile>.csv",
    )
    explain = subparsers.add_parser(
        "explain",
        help="Show why a stored job scored as it did (local only)",
    )
    explain.add_argument("job", help="job id, or its exact listing or apply URL")
    explain.add_argument("--profile", action="append", dest="profiles")
    funnel = subparsers.add_parser(
        "funnel",
        help="Show the funnel counts of recent runs (local only)",
    )
    funnel.add_argument("--runs", type=int, default=7, help="how many runs (default 7)")
    queries = subparsers.add_parser(
        "queries",
        help="Show what each Himalayas query found in recent runs (local only)",
    )
    queries.add_argument(
        "--runs", type=int, default=7, help="how many runs (default 7)"
    )
    dupes = subparsers.add_parser(
        "dupes", help="List likely duplicate stored jobs (local only)"
    )
    dupes.add_argument(
        "--days", type=int, help="how far back (default: the maximum job age)"
    )
    feedback = subparsers.add_parser(
        "feedback",
        help="Count your good and bad verdicts per profile (local only)",
    )
    feedback.add_argument("--profile", action="append", dest="profiles")
    answer = subparsers.add_parser(
        "answer",
        help="Match form questions to your answers file (local only)",
    )
    answer.add_argument(
        "file", nargs="?", help="questions, one per line (default: standard input)"
    )
    answer.add_argument("--profile", help="use this profile's answer overrides")
    answer.add_argument(
        "--answers",
        default=str(DEFAULT_ANSWERS_PATH),
        help="answers file (default: private/answers.yaml)",
    )
    web = subparsers.add_parser(
        "web",
        help="Serve the local app: answer forms and track jobs (local only)",
    )
    web.add_argument("--port", type=int, default=8765, help="port (default 8765)")
    web.add_argument(
        "--answers",
        default=str(DEFAULT_ANSWERS_PATH),
        help="answers file (default: private/answers.yaml)",
    )
    return parser


QUERY_RUN_SCAN = 200


def _in_actions(env: Mapping[str, str]) -> bool:
    return env.get("GITHUB_ACTIONS") == "true"


def _cmd_answer(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("answer refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    answers_path = Path(args.answers)
    try:
        answers = load_answers(answers_path)
        text = (
            Path(args.file).read_text(encoding="utf-8")
            if args.file
            else sys.stdin.read()
        )
    except (AnswersError, OSError) as exc:
        print(f"answer: {exc}", file=sys.stderr)
        return 1
    questions = [line.strip() for line in text.splitlines() if line.strip()]
    results = [match_question(q, answers, args.profile) for q in questions]
    for result in results:
        label = {"match": "MATCH", "unsure": "UNSURE", "no_match": "NO MATCH"}[
            result.outcome
        ]
        print(f"{label:<9} {result.score:.2f}  {result.question}")
        if result.outcome == "match":
            print(f'          matched: "{result.matched_wording}" [{result.entry_id}]')
            lines = (result.answer or "").splitlines() or [""]
            print(f"          answer:  {lines[0]}")
            for line in lines[1:]:
                print(f"                   {line}")
        elif result.outcome == "unsure":
            print(
                f'          closest: "{result.matched_wording}" [{result.entry_id}]'
                " (answer it by hand)"
            )
    counts = {key: sum(r.outcome == key for r in results) for key in OUTCOMES}
    added = record_unmatched(answers_path.parent / "unmatched.yaml", results)
    print(
        f"{counts['match']} match, {counts['unsure']} unsure, "
        f"{counts['no_match']} no match. {added} new in unmatched.yaml"
    )
    logging.getLogger(__name__).info("answer: %s questions", len(results))
    return 0


def open_tracker() -> tuple[TrackerApi, Callable[[], None]]:
    """The tracker and what closes its store. It upgrades the database schema."""
    try:
        settings = Settings.from_env()
        ensure_required_env_vars({"DATABASE_URL"})
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, OSError, ValueError) as exc:
        raise TrackerUnavailable(str(exc)) from None
    try:
        ensure_schema()
        store = storage_pkg.SQLAlchemyStore(settings)
    except (RuntimeError, SQLAlchemyError) as exc:
        raise _unusable_database(exc) from None
    try:
        # Fails here, not on the first click, when the database is unusable.
        for user_id in {profile.user_id for profile in profiles}:
            store.sent_rows(user_id)
    except (RuntimeError, SQLAlchemyError) as exc:
        store.close()
        raise _unusable_database(exc) from None
    return TrackerApi(store, profiles, lambda: datetime.now(UTC)), store.close


def _unusable_database(exc: Exception) -> TrackerUnavailable:
    # The message can name the database host, so only the type is shown.
    return TrackerUnavailable(f"database error ({exc.__class__.__name__})")


def wake_database() -> None:
    """One ``SELECT 1``, so a sleeping hosted database is up by the first click.

    It never upgrades the schema or reads data.
    """
    url = os.getenv("DATABASE_URL", "")
    if not url or url.startswith("sqlite"):
        return
    try:
        create_engine_with_retry(url).dispose()
    except Exception as exc:
        # The message can name the database host.
        logging.getLogger(__name__).warning(
            "database wake failed: %s", type(exc).__name__
        )


def _cmd_web(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("web refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    token = secrets.token_urlsafe(32)
    tracker = LazyTracker(open_tracker)
    wingman = WingmanApi(Path(args.answers), read_input)
    try:
        server = make_server(WebApp(wingman, tracker, token, args.port))
    except (OSError, OverflowError):
        print(
            f"web: cannot use port {args.port}; pick another with --port",
            file=sys.stderr,
        )
        return 1
    # Printed, never logged: the token in it unlocks the page.
    print(f"Open http://127.0.0.1:{args.port}/?token={token}", flush=True)
    print("Press Ctrl-C to stop.", flush=True)
    threading.Thread(target=wake_database, daemon=True).start()
    try:
        with server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        tracker.close()
    return 0


def _load_profiles_for_logging() -> list[Profile] | None:
    try:
        return load_profiles()
    except Exception:
        return None


def _database_failure(command: str, exc: Exception) -> int:
    # The message can name the database host, so only the type is shown.
    print(f"{command}: database error ({exc.__class__.__name__})", file=sys.stderr)
    return 1


def _cmd_export_review(env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("export-review refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    since = datetime.now(UTC) - timedelta(days=settings.max_age_days)
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            for profile in profiles:
                rows = build_rows(store, profile, since)
                name = re.sub(r"[^A-Za-z0-9_-]", "_", profile.id)
                path = Path("review") / f"{name}.csv"
                write_csv(path, rows)
                print(f"{path}: {len(rows)} jobs")
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("export-review", exc)
    return 0


def _cmd_explain(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("explain refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    wanted = set(args.profiles or [])
    unknown = wanted - {profile.id for profile in profiles}
    if unknown:
        print(f"unknown profile: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 1
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            job = store.find_job(args.job)
            if job is None or job.id is None:
                print("no stored job matches", file=sys.stderr)
                return 1
            print("\n".join(format_job_header(job)))
            for profile in profiles:
                if wanted and profile.id not in wanted:
                    continue
                evaluation = store.get_evaluation(profile.user_id, profile.id, job.id)
                print("\n".join(format_explain(job, profile.id, evaluation)))
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("explain", exc)
    return 0


def _cmd_funnel(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("funnel refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    if args.runs < 1:
        print("--runs must be at least 1", file=sys.stderr)
        return 1
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
    except MissingRequiredEnvVarsError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            lines = format_funnel(store.get_recent_runs(args.runs))
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("funnel", exc)
    print("\n".join(lines) if lines else "no runs stored")
    return 0


def _cmd_dupes(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("dupes refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    if args.days is not None and args.days < 1:
        print("--days must be at least 1", file=sys.stderr)
        return 1
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
    except MissingRequiredEnvVarsError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    days = args.days or settings.max_age_days
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            jobs = store.get_jobs_posted_since(datetime.now(UTC) - timedelta(days=days))
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("dupes", exc)
    path = Path("review") / "dupes.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(format_dupes(jobs)) + "\n", encoding="utf-8")
    print("\n".join(format_summary(jobs, days)))
    print(f"\nFull list: {path}")
    return 0


def _cmd_queries(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("queries refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    if args.runs < 1:
        print("--runs must be at least 1", file=sys.stderr)
        return 1
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            # Preview and send runs hold no query stats, so look further back.
            runs = [
                run
                for run in store.get_recent_runs(QUERY_RUN_SCAN)
                if (run.source_stats or {}).get("himalayas", {}).get("queries")
            ][: args.runs]
            common = settings.sources["himalayas"].queries
            owners: dict[str, set[str]] = {}
            for profile in profiles:
                for query in himalayas_queries(profile, common):
                    owners.setdefault(query.casefold(), set()).add(profile.id)
            good = _good_job_ids(store, runs, profiles)
            lines = format_queries(runs, good, owners)
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("queries", exc)
    print("\n".join(lines) if lines else "no per-query stats stored")
    return 0


def _good_job_ids(
    store: storage_pkg.SQLAlchemyStore,
    runs: list[RunRecord],
    profiles: list[Profile],
) -> dict[str, set[str]]:
    source_ids = {
        job_id
        for run in runs
        for query in run.source_stats["himalayas"]["queries"].values()
        for job_id in query["ids"]
    }
    job_ids = store.job_ids_by_source_ids("himalayas", source_ids)
    good: dict[str, set[str]] = {}
    for profile in profiles:
        stored = store.get_evaluations(profile.user_id, profile.id, job_ids.values())
        passed = {
            job_id
            for job_id, evaluation in stored.items()
            if evaluation.status in ("sent", "eligible_not_sent")
            and evaluation.fit >= profile.min_fit
        }
        good[profile.id] = {
            source_id for source_id, job_id in job_ids.items() if job_id in passed
        }
    return good


def _cmd_feedback(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    if _in_actions(env):
        print("feedback refuses to run in GitHub Actions", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    try:
        ensure_required_env_vars({"DATABASE_URL"})
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    wanted = set(args.profiles or [])
    unknown = wanted - {profile.id for profile in profiles}
    if unknown:
        print(f"unknown profile: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 1
    if wanted:
        profiles = [profile for profile in profiles if profile.id in wanted]
    try:
        store = storage_pkg.SQLAlchemyStore(settings)
        try:
            user_ids = {profile.user_id for profile in profiles}
            sent = {user_id: store.sent_rows(user_id) for user_id in user_ids}
        finally:
            store.close()
    except (RuntimeError, SQLAlchemyError) as exc:
        return _database_failure("feedback", exc)
    for profile in profiles:
        rows = [row for row in sent[profile.user_id] if row.profile_id == profile.id]
        print("\n".join(format_feedback(profile.id, rows)))
    return 0


def _cmd_validate_profile(env: Mapping[str, str]) -> int:
    errors, warnings = validate_profile()
    if _in_actions(env):
        if warnings:
            print(f"{len(warnings)} warnings", file=sys.stderr)
        if errors:
            print("Profile is invalid.", file=sys.stderr)
            print(f"{len(errors)} errors", file=sys.stderr)
            return 1
        print("Profile is valid.")
        return 0
    for warning in warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    for error in errors:
        print(f"Error: {error}", file=sys.stderr)
    if errors:
        return 1
    print("Profile is valid.")
    return 0


def _enabled_source_names(settings: Settings) -> list[str]:
    return [
        name
        for name, source in settings.sources.items()
        if source.enabled and name in sources.list_sources()
    ]


def _previous_fetch_incomplete(store: storage_pkg.SQLAlchemyStore) -> bool:
    from job_digest.pipeline import latest_fetch_run

    recent = list(store.get_recent_runs(1))
    if recent and recent[0].outcome == "running":
        return True
    last = latest_fetch_run(store)
    if last is None:
        return False
    if last.funnel.get("fetch_complete", 1):
        return False
    # Only Himalayas pages, so another source failing leaves no gap to refill.
    if not last.source_stats:
        return True
    return bool(last.source_stats.get("himalayas", {}).get("failed_queries"))


def _source_client(counter: RequestCounter) -> HttpClient:
    return HttpClient(
        user_agent="JobDigest/0.1 (+https://github.com/Mshardul/job-digest)",
        delay_seconds=lambda: random.uniform(1.0, 2.0),
        request_counter=counter,
    )


def _build_sources(
    settings: Settings, store: storage_pkg.SQLAlchemyStore
) -> list[sources.Source]:
    built: list[sources.Source] = []
    resume = _previous_fetch_incomplete(store)
    known_ids = set() if resume else store.known_source_job_ids("himalayas")

    def is_known(source_job_id: str) -> bool:
        return source_job_id in known_ids

    for name in _enabled_source_names(settings):
        if name == "jobicy":
            built.append(
                sources.JobicySource(
                    client=_source_client(RequestCounter()),
                    now=lambda: datetime.now(UTC),
                )
            )
        if name == "remoteok":
            built.append(
                sources.RemoteOkSource(
                    client=_source_client(RequestCounter()),
                    now=lambda: datetime.now(UTC),
                )
            )
        if name == "wwr":
            built.append(
                sources.WwrSource(
                    client=_source_client(RequestCounter()),
                    now=lambda: datetime.now(UTC),
                )
            )
        if name != "himalayas":
            continue
        counter = RequestCounter()

        def make_client(counter: RequestCounter = counter) -> HttpClient:
            return _source_client(counter)

        built.append(
            sources.HimalayasSource(
                client=None,
                client_factory=make_client,
                is_known=is_known,
                now=lambda: datetime.now(UTC),
                max_workers=1,  # parallel searches drew HTTP 429
            )
        )
    return built


def _run_command(
    *,
    fetch: bool,
    evaluate: bool,
    send: bool,
    print_preview: bool,
    enabled_only: bool,
    profile_ids: list[str] | None,
    env: Mapping[str, str],
    refuse_in_actions: str | None = None,
    check_schema_only: str | None = None,
) -> int:
    in_actions = _in_actions(env)
    if refuse_in_actions and in_actions:
        print(f"{refuse_in_actions} refuses to run in GitHub Actions", file=sys.stderr)
        return 2

    settings = Settings.from_env()
    source_names = _enabled_source_names(settings)
    required = collect_required_env(
        source_names,
        "sqlalchemy",
        ["smtp"] if send else [],
        "compact",
    )
    if not send:
        required.discard("SMTP_HOST")
        required.discard("SMTP_PORT")
        required.discard("SMTP_USERNAME")
        required.discard("SMTP_PASSWORD")
        required.discard("NOTIFY_TO")
    try:
        ensure_required_env_vars(required)
        profiles = load_profiles()
    except (MissingRequiredEnvVarsError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if profile_ids:
        known = {profile.id for profile in profiles}
        missing = [profile_id for profile_id in profile_ids if profile_id not in known]
        if missing:
            if in_actions:
                print("Unknown profile id.", file=sys.stderr)
            else:
                print(
                    "Unknown profile id: " + ", ".join(missing),
                    file=sys.stderr,
                )
            return 1
        profiles = [profile for profile in profiles if profile.id in profile_ids]
    elif enabled_only:
        profiles = [profile for profile in profiles if profile.enabled]

    logger = logging.getLogger(__name__)
    try:
        if check_schema_only is None:
            logger.info("migrating database")
            ensure_schema()
        elif not schema_is_current():
            print(
                f"{check_schema_only}: database schema does not match this code. "
                "If the code is newer, `job-digest fetch` upgrades it.",
                file=sys.stderr,
            )
            return 1
        setup_logging(_load_profiles_for_logging())
        logger.info("opening database")
        store = storage_pkg.SQLAlchemyStore(settings)
    except Exception as exc:
        logger.error("pipeline failed: %s", exc.__class__.__name__)
        return 1
    setup_logging(_load_profiles_for_logging())
    logger.info("database ready")
    renderer = renderers.CompactRenderer()
    notifier = notifiers.SmtpNotifier() if send else None
    notify_to = os.getenv("NOTIFY_TO", "")
    built_sources: list[sources.Source] = []
    try:
        built_sources = _build_sources(settings, store) if fetch else []
        summary = run_pipeline(
            settings,
            profiles,
            store,
            built_sources,
            renderer,
            notifier,
            datetime.now(UTC),
            notify_to,
            fetch=fetch,
            evaluate=evaluate,
        )
    except Exception as exc:
        logger.error("pipeline failed: %s", exc.__class__.__name__)
        if exc.__class__.__name__ == "DataError":
            logger.error("database rejected a stored value; schema may be too narrow")
        return 1
    finally:
        for source in built_sources:
            client = getattr(source, "_client", None)
            close = getattr(client, "close", None)
            if callable(close):
                close()
        store.close()

    if summary.store_failures:
        logger.info("store failures: %s", len(summary.store_failures))
        if not in_actions:
            for failure in summary.store_failures:
                print(
                    f"could not store {failure.source} "
                    f"{failure.source_job_id}: {failure.reason}"
                )

    if print_preview:
        for result in summary.per_profile.values():
            if result.preview is not None:
                print(result.preview.subject)
                print(result.preview.text)
    return 0 if summary.outcome == "ok" else 1


def main(
    argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None
) -> int:
    env = os.environ if env is None else env
    if os.getenv("PYTEST_CURRENT_TEST") is None:
        load_local_config()
    profiles = _load_profiles_for_logging()
    setup_logging(profiles)

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "validate-profile":
        return _cmd_validate_profile(env)
    if args.command == "run":
        return _run_command(
            fetch=True,
            evaluate=True,
            send=True,
            print_preview=False,
            enabled_only=True,
            profile_ids=None,
            env=env,
        )
    if args.command == "export-review":
        return _cmd_export_review(env)
    if args.command == "explain":
        return _cmd_explain(args, env)
    if args.command == "funnel":
        return _cmd_funnel(args, env)
    if args.command == "dupes":
        return _cmd_dupes(args, env)
    if args.command == "queries":
        return _cmd_queries(args, env)
    if args.command == "feedback":
        return _cmd_feedback(args, env)
    if args.command == "answer":
        return _cmd_answer(args, env)
    if args.command == "web":
        return _cmd_web(args, env)
    if args.command == "dry-run":
        return _run_command(
            fetch=True,
            evaluate=True,
            send=False,
            print_preview=True,
            enabled_only=False,
            profile_ids=args.profiles,
            refuse_in_actions="dry-run",
            check_schema_only="dry-run",
            env=env,
        )
    if args.command == "fetch":
        return _run_command(
            fetch=True,
            evaluate=False,
            send=False,
            print_preview=False,
            enabled_only=args.enabled,
            profile_ids=args.profiles,
            env=env,
        )
    if args.command == "preview":
        return _run_command(
            fetch=False,
            evaluate=True,
            send=False,
            print_preview=True,
            enabled_only=False,
            profile_ids=args.profiles,
            refuse_in_actions="preview",
            check_schema_only="preview",
            env=env,
        )
    if args.command == "send":
        return _run_command(
            fetch=False,
            evaluate=True,
            send=True,
            print_preview=False,
            enabled_only=True,
            profile_ids=None,
            env=env,
        )
    parser.error("a command is required")
    return 2
