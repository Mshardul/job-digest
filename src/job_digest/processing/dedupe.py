"""Skip a job that another source already covers (SPEC §5.4)."""

from __future__ import annotations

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
) -> list[tuple[Job, ScoreResult]]:
    """Drop copies of jobs already sent, or listed by the primary source.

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
    return kept
