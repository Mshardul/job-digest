from __future__ import annotations

from datetime import UTC, datetime, timedelta

from job_digest.models.job import Job
from job_digest.processing.dedupe import one_per_group
from job_digest.processing.scoring import ScoreResult

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def _scored(
    job_id: int,
    source: str = "himalayas",
    fit: int = 80,
    original: int | None = None,
    age_days: int = 0,
    company: str = "example co",
) -> tuple[Job, ScoreResult]:
    job = Job(
        id=job_id,
        duplicate_of=original,
        source=source,  # type: ignore[arg-type]
        source_job_id=str(job_id),
        source_url=f"https://example.test/{job_id}",
        apply_url=f"https://example.test/{job_id}",
        title="Tech Lead",
        title_normalized="tech lead",
        company=company,
        company_normalized=company,
        posted_at=NOW - timedelta(days=age_days),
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


def _ids(
    scored: list,
    sent: set[int] | None = None,
    recent: set[tuple[str, str]] | None = None,
) -> list[int | None]:
    since = NOW - timedelta(days=7)
    kept = one_per_group(scored, sent or set(), recent or set(), 45, since)
    return [job.id for job, _result in kept]


def test_same_source_copies_give_one() -> None:
    assert _ids([_scored(1), _scored(2, original=1)]) == [1]


def test_sent_group_drops_every_copy() -> None:
    scored = [_scored(2, original=1), _scored(3, "wwr", original=1), _scored(4)]
    assert _ids(scored, {1}) == [4]


def test_himalayas_beats_a_higher_score() -> None:
    scored = [_scored(1, "wwr", fit=90), _scored(2, fit=60, original=1)]
    assert _ids(scored) == [2]


def test_recent_beats_a_higher_score() -> None:
    scored = [_scored(1, "wwr", fit=90, age_days=20), _scored(2, "jobicy", original=1)]
    assert _ids(scored) == [2]


def test_higher_score_then_newer_then_lower_id() -> None:
    assert _ids([_scored(1, fit=60), _scored(2, fit=70, original=1)]) == [2]
    assert _ids([_scored(1, age_days=1), _scored(2, original=1)]) == [2]
    assert _ids([_scored(2, original=1), _scored(1)]) == [1]


def test_copy_below_min_fit_does_not_block_another() -> None:
    scored = [_scored(1, fit=10), _scored(2, "wwr", original=1)]
    assert _ids(scored) == [2]


def test_group_with_no_fitting_copy_is_left_alone() -> None:
    scored = [_scored(1, fit=10), _scored(2, fit=20, original=1)]
    assert _ids(scored) == [1, 2]


def test_separate_jobs_are_kept_in_order() -> None:
    assert _ids([_scored(3), _scored(1, "wwr", company="other co")]) == [3, 1]


def test_recently_sent_title_blocks_an_unmarked_copy() -> None:
    scored = [_scored(3), _scored(4, company="other co")]
    assert _ids(scored, recent={("example co", "Tech Lead (Remote)")}) == [4]


def test_two_groups_with_one_title_give_one() -> None:
    assert _ids([_scored(1, fit=60), _scored(2, fit=70)]) == [2]


def test_jobs_without_company_never_match() -> None:
    scored = [_scored(1, company=""), _scored(2, company="")]
    assert _ids(scored, recent={("", "Tech Lead")}) == [1, 2]
