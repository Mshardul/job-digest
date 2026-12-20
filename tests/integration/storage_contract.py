"""Shared storage assertions reused by SQLite and Postgres tests."""

from __future__ import annotations

from datetime import UTC, datetime

from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore


def assert_job_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    store.upsert_jobs([sample_job])
    retrieved = store.get_job(sample_job.source, sample_job.source_job_id)

    assert retrieved is not None
    assert retrieved.source == sample_job.source
    assert retrieved.source_job_id == sample_job.source_job_id
    assert retrieved.title == sample_job.title
    assert retrieved.company == sample_job.company
    assert retrieved.posted_at == sample_job.posted_at
    assert retrieved.posted_at.tzinfo is not None
    assert retrieved.first_seen_at.tzinfo is not None
    assert retrieved.last_seen_at.tzinfo is not None
    assert retrieved.tags == sample_job.tags


def assert_evaluation_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None

    eval_with_job_id = JobEvaluation(
        user_id=sample_evaluation.user_id,
        profile_id=sample_evaluation.profile_id,
        job_id=job.id,
        status=sample_evaluation.status,
        fit=sample_evaluation.fit,
        score=sample_evaluation.score,
        score_breakdown=sample_evaluation.score_breakdown,
        matched_skills=sample_evaluation.matched_skills,
        exclusion_reason=sample_evaluation.exclusion_reason,
        region_source=sample_evaluation.region_source,
        profile_version=sample_evaluation.profile_version,
        evaluated_at=sample_evaluation.evaluated_at,
    )

    store.upsert_evaluations([eval_with_job_id])
    retrieved = store.get_evaluation(
        eval_with_job_id.user_id,
        eval_with_job_id.profile_id,
        eval_with_job_id.job_id,
    )

    assert retrieved is not None
    assert retrieved.user_id == eval_with_job_id.user_id
    assert retrieved.profile_id == eval_with_job_id.profile_id
    assert retrieved.job_id == eval_with_job_id.job_id
    assert retrieved.status == eval_with_job_id.status
    assert retrieved.fit == eval_with_job_id.fit
    assert retrieved.score == eval_with_job_id.score
    assert retrieved.score_breakdown == eval_with_job_id.score_breakdown
    assert retrieved.matched_skills == eval_with_job_id.matched_skills
    assert retrieved.evaluated_at.tzinfo is not None


def assert_sent_history_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None

    sent_with_job_id = SentRecord(
        user_id=sample_sent_record.user_id,
        profile_id=sample_sent_record.profile_id,
        job_id=job.id,
        sent_at=sample_sent_record.sent_at,
        run_id=sample_sent_record.run_id,
    )

    store.add_sent(sent_with_job_id)
    assert store.has_been_sent(
        sent_with_job_id.user_id,
        sent_with_job_id.profile_id,
        sent_with_job_id.job_id,
    )
    assert not store.has_been_sent(
        "other-user", sent_with_job_id.profile_id, sent_with_job_id.job_id
    )


def assert_same_job_can_be_sent_to_two_profiles(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None
    sent_at = datetime(2024, 1, 16, 9, 30, 0, tzinfo=UTC)

    store.add_sent(
        SentRecord(
            user_id="test-user",
            profile_id="a",
            job_id=job.id,
            sent_at=sent_at,
            run_id=1,
        )
    )
    store.add_sent(
        SentRecord(
            user_id="test-user",
            profile_id="b",
            job_id=job.id,
            sent_at=sent_at,
            run_id=1,
        )
    )

    assert store.has_been_sent("test-user", "a", job.id)
    assert store.has_been_sent("test-user", "b", job.id)
    assert not store.has_been_sent("test-user", "c", job.id)


def assert_evaluations_are_separate_per_profile(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None
    evaluated_at = datetime(2024, 1, 16, 9, 0, 0, tzinfo=UTC)

    store.upsert_evaluations(
        [
            JobEvaluation(
                user_id="test-user",
                profile_id="a",
                job_id=job.id,
                status="eligible_not_sent",
                fit=70,
                score=70,
                score_breakdown={},
                matched_skills=[],
                exclusion_reason=None,
                region_source="structured",
                profile_version=1,
                evaluated_at=evaluated_at,
            ),
            JobEvaluation(
                user_id="test-user",
                profile_id="b",
                job_id=job.id,
                status="excluded",
                fit=10,
                score=10,
                score_breakdown={},
                matched_skills=[],
                exclusion_reason="region",
                region_source="structured",
                profile_version=2,
                evaluated_at=evaluated_at,
            ),
        ]
    )

    eval_a = store.get_evaluation("test-user", "a", job.id)
    eval_b = store.get_evaluation("test-user", "b", job.id)
    assert eval_a is not None
    assert eval_b is not None
    assert eval_a.status == "eligible_not_sent"
    assert eval_b.status == "excluded"
    assert eval_a.fit == 70
    assert eval_b.fit == 10
    assert store.get_evaluation("test-user", "c", job.id) is None


def assert_sent_job_ids_per_profile(store: SQLAlchemyStore, sample_job: Job) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None
    sent_at = datetime(2024, 1, 16, 9, 30, 0, tzinfo=UTC)
    store.add_sent(
        SentRecord(
            user_id="test-user",
            profile_id="a",
            job_id=job.id,
            sent_at=sent_at,
            run_id=1,
        )
    )

    assert store.sent_job_ids("test-user", "a") == {job.id}
    assert store.sent_job_ids("test-user", "b") == set()


def assert_batch_upsert_stores_every_job(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    jobs = [
        sample_job.model_copy(
            update={
                "source_job_id": f"batch-{index}",
                "source_url": f"https://example.test/jobs/batch-{index}",
            }
        )
        for index in range(3)
    ]
    result = store.upsert_jobs(jobs)
    assert result.stored == 3
    assert result.failures == []
    for job in jobs:
        retrieved = store.get_job(job.source, job.source_job_id)
        assert retrieved is not None
        assert retrieved.source_job_id == job.source_job_id
