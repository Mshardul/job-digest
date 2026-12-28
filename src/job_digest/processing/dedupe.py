"""Skip a job that another source already covers."""

from __future__ import annotations

from datetime import datetime

from job_digest.models.job import Job
from job_digest.processing.normalize import normalize_title
from job_digest.processing.scoring import ScoreResult

PRIMARY_SOURCE = "himalayas"

JobKey = tuple[str, str]


def _key(company_normalized: str, title_normalized: str) -> JobKey | None:
    if not company_normalized or not title_normalized:
        return None
    return company_normalized, title_normalized


def drop_cross_source_duplicates(
    scored: list[tuple[Job, ScoreResult]],
    sent_keys: set[tuple[str, str, str]],
    min_fit: int,
    recent_after: datetime | None = None,
) -> list[tuple[Job, ScoreResult]]:
    """Keep one source per job among new, sent and primary copies.

    Jobs from the same source are never matched against each other.
    """
    sent_sources: dict[JobKey, set[str]] = {}
    for source, company, title in sent_keys:
        key = _key(company, title)
        if key:
            sent_sources.setdefault(key, set()).add(source)
    primary = {
        key
        for job, result in scored
        if job.source == PRIMARY_SOURCE and result.fit >= min_fit
        if (key := _key(job.company_normalized, normalize_title(job.title)))
    }
    kept: list[tuple[Job, ScoreResult]] = []
    for job, result in scored:
        key = _key(job.company_normalized, normalize_title(job.title))
        if key:
            if sent_sources.get(key, set()) - {job.source}:
                continue
            if job.source != PRIMARY_SOURCE and key in primary:
                continue
        kept.append((job, result))
    return _drop_weaker_copies(kept, min_fit, recent_after)


def _drop_weaker_copies(
    scored: list[tuple[Job, ScoreResult]],
    min_fit: int,
    recent_after: datetime | None,
) -> list[tuple[Job, ScoreResult]]:
    best: dict[JobKey, tuple[tuple[bool, int, datetime], str]] = {}
    for job, result in scored:
        key = _key(job.company_normalized, normalize_title(job.title))
        if not key or job.source == PRIMARY_SOURCE or result.fit < min_fit:
            continue
        # Ranked the way selection ranks, so the kept copy is never the weaker one.
        recent = recent_after is None or job.posted_at >= recent_after
        rank = (recent, result.score, job.posted_at)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, job.source)
    kept: list[tuple[Job, ScoreResult]] = []
    for job, result in scored:
        key = _key(job.company_normalized, normalize_title(job.title))
        winner = best.get(key) if key else None
        if winner and job.source not in (PRIMARY_SOURCE, winner[1]):
            continue
        kept.append((job, result))
    return kept
