"""Hard filters that exclude jobs per profile."""

from __future__ import annotations

from datetime import datetime, timedelta

from job_digest.config.profile import Profile
from job_digest.models.job import Job
from job_digest.processing.normalize import normalize_title
from job_digest.processing.regions import is_region_eligible, resolve_regions
from job_digest.processing.text import contains_term


def _title_hits(title: str, entries: list[str]) -> bool:
    return any(contains_term(title, entry) for entry in entries)


def _matches_role_tier(job: Job, profile: Profile) -> bool:
    # Computed here, so rows stored by older rules are read correctly.
    title = normalize_title(job.title)
    role_titles = [
        normalize_title(raw_title)
        for tier in profile.role_tiers
        for raw_title in tier.titles
    ]
    return _title_hits(title, role_titles)


def evaluate_gates(
    job: Job,
    profile: Profile,
    now: datetime,
    max_age_days: int,
    sent_ids: set[int],
    regions: list[str] | None = None,
) -> str | None:
    if regions is None:
        regions, _source = resolve_regions(job)
    if not is_region_eligible(regions, profile.eligible_regions):
        return "region"
    if not _matches_role_tier(job, profile):
        return "role"
    if _title_hits(job.title, profile.exclude.roles):
        return "excluded_role"
    if _title_hits(job.title, profile.exclude.levels):
        return "excluded_level"
    if _title_hits(job.title, profile.exclude.title_languages):
        return "excluded_language"
    if job.posted_at < now - timedelta(days=max_age_days):
        return "too_old"
    if job.id is not None and job.id in sent_ids:
        return "already_sent"
    return None
