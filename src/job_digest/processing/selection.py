"""Select the digest shortlist for one profile."""

from __future__ import annotations

from datetime import datetime, timedelta

from job_digest.config.profile import Profile
from job_digest.models.job import Job
from job_digest.processing.scoring import ScoreResult


def select_jobs(
    candidates: list[tuple[Job, ScoreResult]],
    profile: Profile,
    now: datetime,
    recent_days: int,
    top_n: int,
) -> tuple[list[tuple[Job, ScoreResult]], bool]:
    eligible = [
        (job, score) for job, score in candidates if score.fit >= profile.min_fit
    ]
    recent_cut = now - timedelta(days=recent_days)
    recent = [(job, score) for job, score in eligible if job.posted_at >= recent_cut]
    older = [(job, score) for job, score in eligible if job.posted_at < recent_cut]

    def sort_key(item: tuple[Job, ScoreResult]) -> tuple[int, datetime]:
        job, score = item
        return (score.score, job.posted_at)

    recent_sorted = sorted(recent, key=sort_key, reverse=True)
    chosen = recent_sorted[:top_n]
    if len(chosen) < top_n:
        older_sorted = sorted(older, key=sort_key, reverse=True)
        chosen.extend(older_sorted[: top_n - len(chosen)])
        chosen = sorted(chosen, key=sort_key, reverse=True)[:top_n]
    thin_day = len(chosen) < top_n
    return chosen, thin_day
