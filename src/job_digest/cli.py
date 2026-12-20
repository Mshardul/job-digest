"""Command-line interface for Job Digest."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

import job_digest.notifiers as notifiers
import job_digest.renderers as renderers
import job_digest.sources as sources
import job_digest.storage as storage_pkg
from job_digest.config.env import (
    MissingRequiredEnvVarsError,
    collect_required_env,
    ensure_required_env_vars,
)
from job_digest.config.profile import Profile, load_profiles, validate_profile
from job_digest.config.settings import Settings
from job_digest.pipeline import run_pipeline
from job_digest.redaction import setup_logging
from job_digest.sources.http import HttpClient
from job_digest.storage.schema import ensure_schema


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job-digest", description="Job Digest")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("run", help="Run the full daily pipeline")
    dry_run = subparsers.add_parser(
        "dry-run",
        help="Run everything except sending; prints the email with scores",
    )
    dry_run.add_argument("--profile", action="append", dest="profiles")
    subparsers.add_parser("validate-profile", help="Check the profile for errors")
    return parser


def _load_profiles_for_logging() -> list[Profile] | None:
    try:
        return load_profiles()
    except Exception:
        return None


def _cmd_validate_profile() -> int:
    errors, warnings = validate_profile()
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
    recent = list(store.get_recent_runs(1))
    if not recent:
        return False
    last = recent[0]
    return last.outcome == "running" or not last.funnel.get("fetch_complete", 1)


def _build_sources(
    settings: Settings, store: storage_pkg.SQLAlchemyStore
) -> list[sources.Source]:
    client = HttpClient(
        user_agent="JobDigest/0.1 (+https://github.com/Mshardul/job-digest)"
    )
    built: list[sources.Source] = []
    resume = _previous_fetch_incomplete(store)
    known_ids = set() if resume else store.known_source_job_ids("himalayas")

    def is_known(source_job_id: str) -> bool:
        return source_job_id in known_ids

    for name in _enabled_source_names(settings):
        if name != "himalayas":
            continue
        built.append(
            sources.HimalayasSource(
                client=client,
                is_known=is_known,
                now=lambda: datetime.now(UTC),
            )
        )
    return built


def _run_command(*, dry_run: bool, profile_ids: list[str] | None) -> int:
    if dry_run and os.getenv("GITHUB_ACTIONS") == "true":
        print("dry-run refuses to run in GitHub Actions", file=sys.stderr)
        return 2

    settings = Settings.from_env()
    source_names = _enabled_source_names(settings)
    required = collect_required_env(
        source_names,
        "sqlalchemy",
        [] if dry_run else ["smtp"],
        "compact",
    )
    if dry_run:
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

    if dry_run:
        if profile_ids:
            profiles = [profile for profile in profiles if profile.id in profile_ids]
    else:
        profiles = [profile for profile in profiles if profile.enabled]

    logger = logging.getLogger(__name__)
    logger.info("migrating database")
    ensure_schema()
    setup_logging(_load_profiles_for_logging())
    logger.info("opening database")
    store = storage_pkg.SQLAlchemyStore(settings)
    setup_logging(_load_profiles_for_logging())
    logger.info("database ready")
    renderer = renderers.CompactRenderer()
    notifier = None if dry_run else notifiers.SmtpNotifier()
    notify_to = os.getenv("NOTIFY_TO", "")
    try:
        summary = run_pipeline(
            settings,
            profiles,
            store,
            _build_sources(settings, store),
            renderer,
            notifier,
            datetime.now(UTC),
            notify_to,
        )
    except Exception as exc:
        logger.error("pipeline failed: %s", exc.__class__.__name__)
        if exc.__class__.__name__ == "DataError":
            logger.error("database rejected a stored value; schema may be too narrow")
        return 1
    finally:
        store.close()

    if summary.store_failures:
        logger.info("store failures: %s", len(summary.store_failures))
        if os.getenv("GITHUB_ACTIONS") != "true":
            for failure in summary.store_failures:
                print(
                    f"could not store {failure.source} "
                    f"{failure.source_job_id}: {failure.reason}"
                )

    if dry_run:
        for result in summary.per_profile.values():
            if result.preview is not None:
                print(result.preview.subject)
                print(result.preview.text)
    return 0 if summary.outcome == "ok" else 1


def main(argv: Sequence[str] | None = None) -> int:
    profiles = _load_profiles_for_logging()
    setup_logging(profiles)

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "validate-profile":
        return _cmd_validate_profile()
    if args.command == "run":
        return _run_command(dry_run=False, profile_ids=None)
    if args.command == "dry-run":
        return _run_command(dry_run=True, profile_ids=args.profiles)
    logger = logging.getLogger(__name__)
    logger.info("Command %s not yet implemented", args.command)
    return 0
