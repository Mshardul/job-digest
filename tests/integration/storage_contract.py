"""Shared storage assertions reused by SQLite and Postgres tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError

from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, SentRecord
from job_digest.storage.connection import session_scope
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from job_digest.storage.tables import JobStatusHistoryTable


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


def _day(day: int) -> datetime:
    return datetime(2026, 1, day, 23, 30, tzinfo=UTC)


def _send(
    store: SQLAlchemyStore,
    sample_job: Job,
    key: str = "tracked",
    *,
    user_id: str = "u1",
    profile_id: str = "a",
    sent_at: datetime | None = None,
) -> int:
    job = sample_job.model_copy(update={"id": None, "source_job_id": key})
    store.upsert_jobs([job])
    stored = store.get_job(job.source, key)
    assert stored is not None
    assert stored.id is not None
    store.add_sent(
        SentRecord(
            user_id=user_id,
            profile_id=profile_id,
            job_id=stored.id,
            sent_at=sent_at or _day(1),
            run_id=1,
        )
    )
    return stored.id


def _evaluation_for(
    job_id: int, breakdown: dict[str, object], score: int
) -> JobEvaluation:
    return JobEvaluation(
        user_id="u1",
        profile_id="a",
        job_id=job_id,
        status="sent",
        fit=score,
        score=score,
        score_breakdown=breakdown,
        matched_skills=[{"name": "Python"}, {"name": "AWS"}],
        exclusion_reason=None,
        region_source="source",
        profile_version=1,
        evaluated_at=_day(1),
    )


def assert_sent_rows_defaults(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job)

    [row] = store.sent_rows("u1")

    assert (row.job_id, row.profile_id) == (job_id, "a")
    assert row.title == sample_job.title
    assert row.company == sample_job.company
    assert row.apply_url == sample_job.apply_url
    assert (row.status, row.note, row.verdict, row.applied_at) == (
        "new",
        "",
        None,
        None,
    )
    assert (row.score, row.matched_tier, row.skills) == (None, None, [])
    assert (row.breakdown, row.profile_version, row.evaluated_at) == (None,) * 3

    evaluation = _evaluation_for(job_id, {"matched_tier": 30}, 71)
    store.upsert_evaluations([evaluation])

    [row] = store.sent_rows("u1")
    assert (row.score, row.matched_tier, row.skills) == (71, 30, ["Python", "AWS"])
    assert row.breakdown == {"matched_tier": 30}
    assert row.profile_version == evaluation.profile_version
    assert row.evaluated_at == evaluation.evaluated_at


def assert_sent_rows_unscored(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job)
    store.upsert_evaluations([_evaluation_for(job_id, {}, 0)])

    [row] = store.sent_rows("u1")

    assert (row.score, row.matched_tier, row.skills) == (None, None, [])
    assert (row.breakdown, row.profile_version, row.evaluated_at) == (None,) * 3


def assert_tracking_history(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job)

    store.set_tracking("u1", job_id, "new", "", _day(2))
    assert _history_length(store) == 0

    store.set_tracking("u1", job_id, "applied", "", _day(3))
    store.set_tracking("u1", job_id, "applied", "x", _day(4))
    [row] = store.sent_rows("u1")
    assert (row.status, row.note, row.applied_at) == ("applied", "x", _day(3))
    assert _history_length(store) == 1

    store.set_tracking("u1", job_id, "saved", "x", _day(5))
    store.set_tracking("u1", job_id, "applied", "x", _day(6))
    [row] = store.sent_rows("u1")
    assert row.applied_at == _day(6)
    assert _history_length(store) == 3


def assert_batches_are_all_or_nothing(
    store: SQLAlchemyStore, sample_job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _send(store, sample_job, "one")
    second = _send(store, sample_job, "two")
    store.set_statuses([("u1", first), ("u1", second)], "saved", _day(2))
    store.set_verdicts([("u1", "a", first), ("u1", "a", second)], "good", _day(2))
    real_track, real_judge = store._track, store._judge

    def fail_second(real: Any) -> Any:
        def run(session: Any, *args: Any) -> None:
            if second in args:
                raise RuntimeError("database gone")
            real(session, *args)

        return run

    monkeypatch.setattr(store, "_track", fail_second(real_track))
    monkeypatch.setattr(store, "_judge", fail_second(real_judge))
    with pytest.raises(RuntimeError):
        store.set_statuses([("u1", first), ("u1", second)], "applied", _day(3))
    with pytest.raises(RuntimeError):
        store.set_verdicts([("u1", "a", first), ("u1", "a", second)], "bad", _day(3))

    rows = store.sent_rows("u1")
    assert {(row.status, row.verdict) for row in rows} == {("saved", "good")}
    assert _history_length(store) == 2


def _history_length(store: SQLAlchemyStore) -> int:
    with session_scope(store._engine) as session:
        return len(session.execute(select(JobStatusHistoryTable)).scalars().all())


def assert_tracking_shared_verdict_not(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job, profile_id="a")
    _send(store, sample_job, profile_id="b")

    store.set_tracking("u1", job_id, "applied", "note", _day(2))
    store.set_verdict("u1", "a", job_id, "good", _day(2))
    store.set_verdict("u1", "a", job_id, "bad", _day(3))

    rows = {row.profile_id: row for row in store.sent_rows("u1")}
    assert {(r.status, r.note) for r in rows.values()} == {("applied", "note")}
    assert (rows["a"].verdict, rows["b"].verdict) == ("bad", None)

    store.set_verdict("u1", "a", job_id, None, _day(4))
    assert {r.verdict for r in store.sent_rows("u1")} == {None}


def assert_sent_rows_order_and_user(store: SQLAlchemyStore, sample_job: Job) -> None:
    older = _send(store, sample_job, "older", sent_at=_day(1))
    newer = _send(store, sample_job, "newer", sent_at=_day(2))
    _send(store, sample_job, "other", user_id="u2", sent_at=_day(3))

    assert [row.job_id for row in store.sent_rows("u1")] == [newer, older]


def assert_sent_rows_utc(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job, sent_at=_day(1))
    store.set_tracking("u1", job_id, "applied", "", _day(2))

    [row] = store.sent_rows("u1")

    assert row.sent_at.utcoffset() == timedelta(0)
    assert row.applied_at is not None
    assert row.applied_at.utcoffset() == timedelta(0)
    assert (row.sent_at, row.applied_at) == (_day(1), _day(2))


def assert_tracking_partial_update(store: SQLAlchemyStore, sample_job: Job) -> None:
    job_id = _send(store, sample_job)

    store.set_tracking("u1", job_id, None, "first", _day(2))
    store.set_tracking("u1", job_id, "applied", None, _day(3))
    [row] = store.sent_rows("u1")
    assert (row.status, row.note) == ("applied", "first")

    store.set_tracking("u1", job_id, None, "", _day(4))
    [row] = store.sent_rows("u1")
    assert (row.status, row.note, row.applied_at) == ("applied", "", _day(3))
    assert _history_length(store) == 1


def assert_jobs_posted_since(store: SQLAlchemyStore, sample_job: Job) -> None:
    since = datetime(2026, 12, 1, tzinfo=UTC)
    store.upsert_jobs(
        [
            sample_job.model_copy(
                update={"source_job_id": name, "posted_at": since + offset}
            )
            for name, offset in (
                ("before", -timedelta(seconds=1)),
                ("at", timedelta()),
                ("after", timedelta(days=1)),
            )
        ]
    )
    found = store.get_jobs_posted_since(since)
    assert sorted(job.source_job_id for job in found) == ["after", "at"]


def _two_jobs(store: SQLAlchemyStore, sample_job: Job) -> tuple[int, int]:
    store.upsert_jobs(
        [sample_job.model_copy(update={"source_job_id": key}) for key in ("a", "b")]
    )
    ids = store.job_ids_by_source_ids(sample_job.source, ["a", "b"])
    return ids["a"], ids["b"]


def assert_duplicate_marks_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    first, second = _two_jobs(store, sample_job)
    store.set_duplicate_of({second: first})
    marked = store.get_job(sample_job.source, "b")
    assert marked is not None and marked.duplicate_of == first
    rows = {row.id: row for row in store.duplicate_rows()}
    assert rows[second].duplicate_of == first
    assert rows[first].duplicate_of is None
    assert rows[first].posted_at.tzinfo is not None
    assert rows[first].first_seen_at.tzinfo is not None
    store.set_duplicate_of({second: None})
    assert all(row.duplicate_of is None for row in store.duplicate_rows())


def assert_upsert_keeps_duplicate_mark(store: SQLAlchemyStore, sample_job: Job) -> None:
    first, second = _two_jobs(store, sample_job)
    store.set_duplicate_of({second: first})
    store.upsert_jobs(
        [sample_job.model_copy(update={"source_job_id": "b", "title": "New Title"})]
    )
    job = store.get_job(sample_job.source, "b")
    assert job is not None
    assert (job.title, job.duplicate_of) == ("New Title", first)


def assert_sent_group_ids_per_profile(store: SQLAlchemyStore, sample_job: Job) -> None:
    first, second = _two_jobs(store, sample_job)
    store.upsert_jobs([sample_job.model_copy(update={"source_job_id": "c"})])
    third = store.job_ids_by_source_ids(sample_job.source, ["c"])["c"]
    store.set_duplicate_of({second: first})
    for job_id in (second, third):
        store.add_sent(
            SentRecord(
                user_id="test-user",
                profile_id="a",
                job_id=job_id,
                sent_at=datetime(2026, 1, 16, 9, 30, tzinfo=UTC),
                run_id=1,
            )
        )
    assert store.sent_group_ids("test-user", "a") == {first, third}
    assert store.sent_group_ids("test-user", "b") == set()


def assert_sent_titles_since(store: SQLAlchemyStore, sample_job: Job) -> None:
    since = datetime(2026, 1, 10, tzinfo=UTC)
    for key, profile_id, offset in (
        ("old", "a", -timedelta(seconds=1)),
        ("at", "a", timedelta()),
        ("other", "b", timedelta(days=1)),
    ):
        job = sample_job.model_copy(update={"source_job_id": key, "title": key})
        store.upsert_jobs([job])
        job_id = store.job_ids_by_source_ids(job.source, [key])[key]
        store.add_sent(
            SentRecord(
                user_id="test-user",
                profile_id=profile_id,
                job_id=job_id,
                sent_at=since + offset,
                run_id=1,
            )
        )
    assert store.sent_titles_since("test-user", "a", since) == {
        (sample_job.company_normalized, "at")
    }


JOB_REFERENCES = (
    "profile_job_matches",
    "job_evaluations",
    "sent_history",
    "job_status",
    "job_status_history",
    "job_verdicts",
    "fill_attempts",
)


def assert_user_tables_reference_jobs(store: SQLAlchemyStore) -> None:
    # A fresh connection: SQLite keeps the schema one saw before migrating.
    engine = create_engine(store._engine.url)
    inspector = inspect(engine)
    for table in JOB_REFERENCES:
        targets = [
            (key["constrained_columns"], key["referred_table"])
            for key in inspector.get_foreign_keys(table)
        ]
        assert (["job_id"], "jobs") in targets, table
    engine.dispose()


def assert_unknown_job_is_refused(store: SQLAlchemyStore) -> None:
    with pytest.raises(IntegrityError):
        store.add_sent(
            SentRecord(
                user_id="test-user",
                profile_id="a",
                job_id=999999,
                sent_at=datetime(2026, 1, 16, tzinfo=UTC),
                run_id=1,
            )
        )


def assert_sent_rows_for_one_job(store: SQLAlchemyStore, sample_job: Job) -> None:
    wanted = _send(store, sample_job, "wanted", sent_at=_day(1))
    _send(store, sample_job, "wanted", profile_id="b", sent_at=_day(2))
    _send(store, sample_job, "other", sent_at=_day(3))
    store.set_tracking("u1", wanted, "applied", "n", _day(4))

    rows = store.sent_rows("u1", wanted)

    assert [(row.job_id, row.profile_id) for row in rows] == [
        (wanted, "b"),
        (wanted, "a"),
    ]
    assert {(row.status, row.applied_at) for row in rows} == {("applied", _day(4))}


def assert_sent_rows_one_light_query(store: SQLAlchemyStore, sample_job: Job) -> None:
    """One round trip, and no job description, which no page shows."""
    _send(store, sample_job)
    statements: list[str] = []

    def record(conn, cursor, statement, *args) -> None:  # type: ignore[no-untyped-def]
        statements.append(statement)

    event.listen(store._engine, "before_cursor_execute", record)
    try:
        store.sent_rows("u1")
    finally:
        event.remove(store._engine, "before_cursor_execute", record)
    queries = [text for text in statements if text != "SELECT 1"]
    assert len(queries) == 1
    assert "description" not in queries[0]
