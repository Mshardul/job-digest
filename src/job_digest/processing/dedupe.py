"""Send one listing for each job."""

from __future__ import annotations

from datetime import datetime

from job_digest.models.job import Job
from job_digest.processing.normalize import normalize_title
from job_digest.processing.scoring import ScoreResult

PRIMARY_SOURCE = "himalayas"


def _group(job: Job) -> int | None:
    return job.duplicate_of or job.id


def _title_key(company_normalized: str, title: str) -> tuple[str, str] | None:
    key = company_normalized, normalize_title(title)
    return key if all(key) else None


def one_per_group(
    scored: list[tuple[Job, ScoreResult]],
    sent_groups: set[int],
    sent_titles: set[tuple[str, str]],
    min_fit: int,
    recent_after: datetime | None = None,
) -> list[tuple[Job, ScoreResult]]:
    """Drop what was already sent, and every copy but the best of the rest.

    A title is matched as well as the mark, because a repost past the window is
    marked as a new job. `scored` holds only copies the profile is open to, so a
    closed original never hides an open copy.
    """
    sent_keys = {_title_key(company, title) for company, title in sent_titles} - {None}
    open_jobs = []
    # Blocked first, so a job that cannot be sent never wins over one that can.
    for job, result in scored:
        key = _title_key(job.company_normalized, job.title)
        if _group(job) not in sent_groups and key not in sent_keys:
            open_jobs.append((key or _group(job), job, result))
    best: dict[object, tuple[tuple[bool, bool, int, datetime, int], int]] = {}
    for slot, job, result in open_jobs:
        if slot is None or job.id is None or result.fit < min_fit:
            continue
        # After the source, ranked the way selection ranks.
        rank = (
            job.source == PRIMARY_SOURCE,
            recent_after is None or job.posted_at >= recent_after,
            result.score,
            job.posted_at,
            -job.id,
        )
        if slot not in best or rank > best[slot][0]:
            best[slot] = (rank, job.id)
    return [
        (job, result)
        for slot, job, result in open_jobs
        if slot not in best or best[slot][1] == job.id
    ]
