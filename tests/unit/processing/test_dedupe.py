from __future__ import annotations

from datetime import UTC, datetime

from job_digest.models.job import Job
from job_digest.processing.dedupe import drop_cross_source_duplicates
from job_digest.processing.scoring import ScoreResult

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def _scored(
    source: str, job_id: str, fit: int = 80, company: str = "example co"
) -> tuple[Job, ScoreResult]:
    job = Job(
        source=source,  # type: ignore[arg-type]
        source_job_id=job_id,
        source_url=f"https://example.test/{job_id}",
        apply_url=f"https://example.test/{job_id}",
        title="Tech Lead",
        title_normalized="tech lead",
        company=company,
        company_normalized=company,
        posted_at=NOW,
        first_seen_at=NOW,
        last_seen_at=NOW,
    )
    result = ScoreResult(
        role_points=0,
        matched_tier=None,
        skills=[],
        fit=fit,
        score=fit,
        breakdown={},
    )
    return job, result


def _ids(scored: list, sent: set | None = None) -> list[str]:
    kept = drop_cross_source_duplicates(scored, sent or set(), 45)
    return [job.source_job_id for job, _result in kept]


def test_drops_wwr_copy_of_himalayas_job() -> None:
    assert _ids([_scored("wwr", "w"), _scored("himalayas", "h")]) == ["h"]


def test_drops_job_already_sent_from_other_source() -> None:
    key = ("example co", "tech lead")
    assert _ids([_scored("wwr", "w")], {("himalayas", *key)}) == []
    assert _ids([_scored("himalayas", "h")], {("wwr", *key)}) == []


def test_keeps_wwr_job_when_himalayas_copy_is_below_min_fit() -> None:
    scored = [_scored("wwr", "w"), _scored("himalayas", "h", fit=10)]
    assert _ids(scored) == ["w", "h"]


def test_keeps_same_source_matches() -> None:
    sent = {("himalayas", "example co", "tech lead")}
    scored = [_scored("himalayas", "a"), _scored("himalayas", "b")]
    assert _ids(scored, sent) == ["a", "b"]


def test_never_matches_empty_company() -> None:
    scored = [_scored("wwr", "w", company=""), _scored("himalayas", "h", company="")]
    assert _ids(scored) == ["w", "h"]
