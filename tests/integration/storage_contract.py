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


def assert_batch_evaluation_upsert(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    jobs = []
    for index in range(3):
        job = sample_job.model_copy(
            update={
                "source_job_id": f"eval-batch-{index}",
                "source_url": f"https://example.test/jobs/eval-batch-{index}",
            }
        )
        store.upsert_jobs([job])
        saved = store.get_job(job.source, job.source_job_id)
        assert saved is not None and saved.id is not None
        jobs.append(saved)

    evaluations = [
        JobEvaluation(
            user_id=sample_evaluation.user_id,
            profile_id=sample_evaluation.profile_id,
            job_id=job.id,
            status="eligible_not_sent",
            fit=70 + index,
            score=70 + index,
            score_breakdown={},
            matched_skills=[],
            exclusion_reason=None,
            region_source="structured",
            profile_version=1,
            evaluated_at=sample_evaluation.evaluated_at,
        )
        for index, job in enumerate(jobs)
        if job.id is not None
    ]
    store.upsert_evaluations(evaluations)
    for evaluation in evaluations:
        retrieved = store.get_evaluation(
            evaluation.user_id, evaluation.profile_id, evaluation.job_id
        )
        assert retrieved is not None
        assert retrieved.fit == evaluation.fit

    updated = [
        evaluation.model_copy(update={"fit": 40, "score": 40})
        for evaluation in evaluations
    ]
    store.upsert_evaluations(updated)
    for evaluation in updated:
        retrieved = store.get_evaluation(
            evaluation.user_id, evaluation.profile_id, evaluation.job_id
        )
        assert retrieved is not None
        assert retrieved.fit == 40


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


def assert_profile_job_candidates_are_per_profile(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    job_a = sample_job.model_copy(
        update={
            "source_job_id": "match-a",
            "source_url": "https://example.test/jobs/match-a",
        }
    )
    job_b = sample_job.model_copy(
        update={
            "source_job_id": "match-b",
            "source_url": "https://example.test/jobs/match-b",
        }
    )
    store.upsert_jobs([job_a, job_b])
    saved_a = store.get_job(job_a.source, job_a.source_job_id)
    saved_b = store.get_job(job_b.source, job_b.source_job_id)
    assert saved_a is not None and saved_a.id is not None
    assert saved_b is not None and saved_b.id is not None
    store.link_profile_jobs("test-user", "a", [saved_a.id], sample_job.last_seen_at)
    store.link_profile_jobs("test-user", "b", [saved_b.id], sample_job.last_seen_at)
    store.link_profile_jobs(
        "test-user", "shared", [saved_a.id, saved_b.id], sample_job.last_seen_at
    )

    since = sample_job.posted_at
    assert [
        item.source_job_id
        for item in store.get_jobs_for_evaluation("test-user", "a", since)
    ] == ["match-a"]
    assert [
        item.source_job_id
        for item in store.get_jobs_for_evaluation("test-user", "b", since)
    ] == ["match-b"]
    shared = {
        item.source_job_id
        for item in store.get_jobs_for_evaluation("test-user", "shared", since)
    }
    assert shared == {"match-a", "match-b"}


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


def assert_mark_evaluated_does_not_insert_match(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None and job.id is not None
    store.mark_profile_job_evaluated(
        "test-user",
        "backend-lead",
        job.id,
        1,
        "abc",
        sample_job.last_seen_at,
    )
    version, fingerprint = store.profile_job_match("test-user", "backend-lead", job.id)
    assert version is None and fingerprint is None


def assert_batch_upsert_keeps_same_id_across_sources(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    himalayas = sample_job.model_copy(
        update={
            "source": "himalayas",
            "source_job_id": "shared-id",
            "source_url": "https://example.test/jobs/himalayas-shared",
        }
    )
    jobicy = sample_job.model_copy(
        update={
            "source": "jobicy",
            "source_job_id": "shared-id",
            "source_url": "https://example.test/jobs/jobicy-shared",
        }
    )
    result = store.upsert_jobs([himalayas, jobicy])
    assert result.stored == 2
    assert store.get_job("himalayas", "shared-id") is not None
    assert store.get_job("jobicy", "shared-id") is not None


def assert_add_sent_many_is_idempotent(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None and job.id is not None
    record = sample_sent_record.model_copy(update={"job_id": job.id})
    store.add_sent_many([record])
    store.add_sent_many([record])
    assert store.has_been_sent(record.user_id, record.profile_id, record.job_id)


def assert_batch_match_and_evaluation_reads(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None and job.id is not None
    store.link_profile_jobs(
        "test-user", "backend-lead", [job.id], sample_job.last_seen_at
    )
    store.mark_profile_job_evaluated(
        "test-user",
        "backend-lead",
        job.id,
        1,
        "fingerprint-1",
        sample_job.last_seen_at,
    )
    evaluation = sample_evaluation.model_copy(update={"job_id": job.id})
    store.upsert_evaluations([evaluation])
    matches = store.profile_job_matches("test-user", "backend-lead", [job.id])
    evaluations = store.get_evaluations("test-user", "backend-lead", [job.id])
    assert matches[job.id] == (1, "fingerprint-1")
    assert evaluations[job.id].fit == evaluation.fit


def assert_sent_job_keys_per_profile(store: SQLAlchemyStore, sample_job: Job) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None
    assert job.id is not None
    store.add_sent(
        SentRecord(
            user_id="test-user",
            profile_id="a",
            job_id=job.id,
            sent_at=datetime(2024, 1, 16, 9, 30, 0, tzinfo=UTC),
            run_id=1,
        )
    )
    assert store.sent_job_keys("test-user", "a") == {
        (job.source, job.company_normalized, job.title_normalized)
    }
    assert store.sent_job_keys("test-user", "b") == set()


def assert_find_job_by_id_or_url(store: SQLAlchemyStore, sample_job: Job) -> None:
    store.upsert_jobs([sample_job])
    stored = store.get_job(sample_job.source, sample_job.source_job_id)
    assert stored is not None and stored.id is not None

    for ref in (
        str(stored.id),
        sample_job.source_url,
        sample_job.apply_url,
        sample_job.source_job_id,
    ):
        found = store.find_job(ref)
        assert found is not None and found.id == stored.id
    assert store.find_job("https://example.test/nothing") is None
    assert store.find_job("") is None
    assert store.find_job("9" * 30) is None
