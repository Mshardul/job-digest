from __future__ import annotations

from datetime import timedelta

from job_digest.processing.scoring import ScoreResult
from job_digest.processing.selection import select_jobs
from tests.unit.processing.helpers import NOW, make_job, make_profile


def _score(fit: int) -> ScoreResult:
    return ScoreResult(
        role_points=fit,
        matched_tier=fit,
        skills=[],
        fit=fit,
        score=fit,
        breakdown={},
    )


def test_select_prefers_recent_bucket() -> None:
    profile = make_profile()
    recent = make_job(id=1, posted_at=NOW - timedelta(days=2), title="Recent")
    older = make_job(id=2, posted_at=NOW - timedelta(days=10), title="Older")
    selected, thin = select_jobs(
        [(recent, _score(50)), (older, _score(80))],
        profile,
        NOW,
        recent_days=7,
        top_n=1,
    )
    assert [job.id for job, _ in selected] == [1]
    assert thin is False


def test_select_adds_older_only_when_short() -> None:
    profile = make_profile()
    recent = make_job(id=1, posted_at=NOW - timedelta(days=2))
    older = make_job(id=2, posted_at=NOW - timedelta(days=10))
    selected, _thin = select_jobs(
        [(recent, _score(50)), (older, _score(80))],
        profile,
        NOW,
        recent_days=7,
        top_n=2,
    )
    assert [job.id for job, _ in selected] == [2, 1]


def test_select_ties_broken_by_newer() -> None:
    profile = make_profile()
    newer = make_job(id=1, posted_at=NOW - timedelta(days=1))
    older = make_job(id=2, posted_at=NOW - timedelta(days=3))
    selected, _thin = select_jobs(
        [(older, _score(60)), (newer, _score(60))],
        profile,
        NOW,
        recent_days=7,
        top_n=2,
    )
    assert [job.id for job, _ in selected] == [1, 2]


def test_select_thin_day_flag() -> None:
    profile = make_profile()
    job = make_job(id=1, posted_at=NOW - timedelta(days=1))
    selected, thin = select_jobs(
        [(job, _score(50))],
        profile,
        NOW,
        recent_days=7,
        top_n=10,
    )
    assert len(selected) == 1
    assert thin is True
