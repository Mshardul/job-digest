"""Integration tests for SQLite storage."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, RunRecord, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from tests.integration.storage_contract import (
    assert_add_sent_many_is_idempotent,
    assert_batch_evaluation_upsert,
    assert_batch_match_and_evaluation_reads,
    assert_batch_upsert_keeps_same_id_across_sources,
    assert_batch_upsert_stores_every_job,
    assert_batches_are_all_or_nothing,
    assert_duplicate_marks_round_trip,
    assert_evaluation_round_trip,
    assert_evaluations_are_separate_per_profile,
    assert_find_job_by_id_or_url,
    assert_job_round_trip,
    assert_jobs_posted_since,
    assert_mark_evaluated_does_not_insert_match,
    assert_profile_job_candidates_are_per_profile,
    assert_same_job_can_be_sent_to_two_profiles,
    assert_sent_group_ids_per_profile,
    assert_sent_history_round_trip,
    assert_sent_job_ids_per_profile,
    assert_sent_rows_defaults,
    assert_sent_rows_for_one_job,
    assert_sent_rows_one_light_query,
    assert_sent_rows_order_and_user,
    assert_sent_rows_unscored,
    assert_sent_rows_utc,
    assert_sent_titles_since,
    assert_tracking_history,
    assert_tracking_partial_update,
    assert_tracking_shared_verdict_not,
    assert_unknown_job_is_refused,
    assert_upsert_keeps_duplicate_mark,
    assert_user_tables_reference_jobs,
)


def test_migrate_fresh_database(temp_db: str) -> None:
    os.environ["DATABASE_URL"] = temp_db
    settings = Settings.from_env()
    store = SQLAlchemyStore(settings, migrate=True)
    store.close()

    from sqlalchemy import create_engine, inspect

    engine = create_engine(temp_db)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    assert "jobs" in tables
    assert "job_evaluations" in tables
    assert "sent_history" in tables
    assert "runs" in tables
    assert "profile_job_matches" in tables
    assert "job_status" in tables
    assert "job_status_history" in tables
    assert "job_verdicts" in tables
    engine.dispose()


def test_upgrade_and_downgrade(temp_db: str) -> None:
    from alembic import command
    from alembic.config import Config

    os.environ["DATABASE_URL"] = temp_db
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", temp_db)

    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")

    from sqlalchemy import create_engine, inspect

    engine = create_engine(temp_db)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    # alembic_version table remains after downgrade to base
    user_tables = [t for t in tables if t != "alembic_version"]
    assert len(user_tables) == 0
    engine.dispose()

    command.upgrade(alembic_cfg, "head")


def test_job_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_job_round_trip(store, sample_job)


def test_batch_upsert_stores_every_job(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_batch_upsert_stores_every_job(store, sample_job)


def test_batch_upsert_keeps_same_id_across_sources(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    assert_batch_upsert_keeps_same_id_across_sources(store, sample_job)


def test_failed_batch_retries_rows_and_keeps_good_ones(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    good_a = sample_job.model_copy(
        update={
            "source_job_id": "good-a",
            "source_url": "https://example.test/jobs/good-a",
        }
    )
    bad = sample_job.model_copy(
        update={
            "source_job_id": "bad-row",
            "source_url": "https://example.test/jobs/bad-row",
        }
    )
    good_b = sample_job.model_copy(
        update={
            "source_job_id": "good-b",
            "source_url": "https://example.test/jobs/good-b",
        }
    )
    original = store._write_job_batch

    def write_job_batch(jobs: list[Job]) -> None:
        if len(jobs) > 1:
            raise RuntimeError("batch failed")
        if jobs[0].source_job_id == "bad-row":
            raise RuntimeError("row failed")
        original(jobs)

    store._write_job_batch = write_job_batch  # type: ignore[method-assign]
    result = store.upsert_jobs([good_a, bad, good_b])

    assert store.get_job("himalayas", "good-a") is not None
    assert store.get_job("himalayas", "good-b") is not None
    assert store.get_job("himalayas", "bad-row") is None
    assert result.stored == 2
    assert len(result.failures) == 1
    assert result.failures[0].source_job_id == "bad-row"
    assert "row failed" in result.failures[0].reason


def test_source_job_id_column_accepts_listing_urls(temp_db: str) -> None:
    from sqlalchemy import create_engine, inspect

    os.environ["DATABASE_URL"] = temp_db
    store = SQLAlchemyStore(Settings.from_env(), migrate=True)
    store.close()
    engine = create_engine(temp_db)
    columns = {column["name"]: column for column in inspect(engine).get_columns("jobs")}
    length = getattr(columns["source_job_id"]["type"], "length", None)
    engine.dispose()
    assert length is None or length >= 512


def test_evaluation_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_evaluation_round_trip(store, sample_job, sample_evaluation)


def test_batch_evaluation_upsert(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_batch_evaluation_upsert(store, sample_job, sample_evaluation)


def test_batch_evaluation_upsert_loads_existing_rows_once(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    from sqlalchemy import event

    jobs = []
    for index in range(3):
        job = sample_job.model_copy(
            update={
                "source_job_id": f"eval-count-{index}",
                "source_url": f"https://example.test/jobs/eval-count-{index}",
            }
        )
        store.upsert_jobs([job])
        saved = store.get_job(job.source, job.source_job_id)
        assert saved is not None and saved.id is not None
        jobs.append(saved)

    evaluations = [
        sample_evaluation.model_copy(update={"job_id": job.id, "fit": 50 + index})
        for index, job in enumerate(jobs)
        if job.id is not None
    ]
    selects: list[str] = []

    def before_cursor_execute(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(store._engine, "before_cursor_execute", before_cursor_execute)
    store.upsert_evaluations(evaluations)
    event.remove(store._engine, "before_cursor_execute", before_cursor_execute)
    assert len(selects) == 1


def test_sent_history_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    assert_sent_history_round_trip(store, sample_job, sample_sent_record)


def test_add_sent_many_is_idempotent(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    assert_add_sent_many_is_idempotent(store, sample_job, sample_sent_record)


def test_run_round_trip(store: SQLAlchemyStore, sample_run: RunRecord) -> None:
    run = store.start_run()
    assert run.id is not None
    assert run.started_at.tzinfo is not None
    assert run.outcome == "running"

    run.ended_at = datetime(2024, 1, 16, 9, 0, 0, tzinfo=UTC)
    run.outcome = "success"
    run.source_stats = {"himalayas": {"fetched": 10, "new": 3}}
    run.funnel = {
        "fetched": 10,
        "deduplicated": 8,
        "excluded": 2,
        "scored": 6,
        "selected": 3,
    }
    run.status_counts = {"sent": 3, "eligible_not_sent": 3, "excluded": 2}

    store.finish_run(run)

    recent = list(store.get_recent_runs(10))
    assert len(recent) >= 1
    finished = next((r for r in recent if r.id == run.id), None)
    assert finished is not None
    assert finished.outcome == "success"
    assert finished.ended_at is not None
    assert finished.ended_at.tzinfo is not None
    assert finished.source_stats == run.source_stats
    assert finished.funnel == run.funnel
    assert finished.status_counts == run.status_counts


def test_unique_constraint_duplicate_job(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    store.upsert_jobs([sample_job])
    store.upsert_jobs([sample_job])

    jobs = list(
        store.get_jobs_for_evaluation(
            "test-user", "backend-lead", datetime(2024, 1, 1, tzinfo=UTC)
        )
    )
    assert len(jobs) == 1


def test_second_user_no_schema_change(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None

    eval_user1 = JobEvaluation(
        user_id="user-1",
        profile_id="backend-lead",
        job_id=job.id,
        status="eligible_not_sent",
        fit=75,
        score=85,
        score_breakdown={},
        matched_skills=[],
        exclusion_reason=None,
        region_source="structured",
        profile_version=1,
        evaluated_at=datetime.now(UTC),
    )
    eval_user2 = JobEvaluation(
        user_id="user-2",
        profile_id="backend-lead",
        job_id=job.id,
        status="sent",
        fit=80,
        score=90,
        score_breakdown={},
        matched_skills=[],
        exclusion_reason=None,
        region_source="structured",
        profile_version=1,
        evaluated_at=datetime.now(UTC),
    )

    store.upsert_evaluations([eval_user1, eval_user2])

    e1 = store.get_evaluation("user-1", "backend-lead", job.id)
    e2 = store.get_evaluation("user-2", "backend-lead", job.id)
    assert e1 is not None
    assert e2 is not None
    assert e1.user_id == "user-1"
    assert e2.user_id == "user-2"
    assert e1.status == "eligible_not_sent"
    assert e2.status == "sent"


def test_same_job_can_be_sent_to_two_profiles(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    assert_same_job_can_be_sent_to_two_profiles(store, sample_job)


def test_evaluations_are_separate_per_profile(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    assert_evaluations_are_separate_per_profile(store, sample_job)


def test_sent_job_ids_per_profile(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_job_ids_per_profile(store, sample_job)


def test_profile_job_candidates_are_per_profile(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    assert_profile_job_candidates_are_per_profile(store, sample_job)


def test_mark_evaluated_does_not_insert_match(
    store: SQLAlchemyStore, sample_job: Job
) -> None:
    assert_mark_evaluated_does_not_insert_match(store, sample_job)


def test_batch_match_and_evaluation_reads(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_batch_match_and_evaluation_reads(store, sample_job, sample_evaluation)


def test_migration_creates_profile_keyed_tables(temp_db: str) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    os.environ["DATABASE_URL"] = temp_db
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", temp_db)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(temp_db)
    inspector = inspect(engine)
    for table in ("job_evaluations", "sent_history"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert "profile_id" in columns
        pk = inspector.get_pk_constraint(table)
        assert pk["constrained_columns"] == ["user_id", "profile_id", "job_id"]
    engine.dispose()


def test_find_job_by_id_or_url(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_find_job_by_id_or_url(store, sample_job)


def test_sent_rows_defaults(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_defaults(store, sample_job)


def test_sent_rows_order_and_user(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_order_and_user(store, sample_job)


def test_sent_rows_unscored(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_unscored(store, sample_job)


def test_sent_rows_for_one_job(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_for_one_job(store, sample_job)


def test_sent_rows_one_light_query(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_one_light_query(store, sample_job)


def test_sent_rows_utc(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_rows_utc(store, sample_job)


def test_batches_are_all_or_nothing(
    store: SQLAlchemyStore, sample_job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert_batches_are_all_or_nothing(store, sample_job, monkeypatch)


def test_tracking_history(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_tracking_history(store, sample_job)


def test_tracking_shared_verdict_not(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_tracking_shared_verdict_not(store, sample_job)


def test_tracking_partial_update(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_tracking_partial_update(store, sample_job)


def test_jobs_posted_since(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_jobs_posted_since(store, sample_job)


def test_duplicate_marks_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_duplicate_marks_round_trip(store, sample_job)


def test_upsert_keeps_duplicate_mark(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_upsert_keeps_duplicate_mark(store, sample_job)


def test_sent_group_ids_per_profile(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_group_ids_per_profile(store, sample_job)


def test_sent_titles_since(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_sent_titles_since(store, sample_job)


def test_user_tables_reference_jobs(store: SQLAlchemyStore) -> None:
    assert_user_tables_reference_jobs(store)


def test_unknown_job_is_refused(store: SQLAlchemyStore) -> None:
    assert_unknown_job_is_refused(store)
