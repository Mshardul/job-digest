"""Integration tests for Postgres storage."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from job_digest.storage.tables import Base
from tests.integration.guard import require_test_database
from tests.integration.storage_contract import (
    assert_add_sent_many_is_idempotent,
    assert_batch_evaluation_upsert,
    assert_batch_match_and_evaluation_reads,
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

if os.getenv("JOB_DIGEST_TEST_POSTGRES_URL"):
    require_test_database(os.environ["JOB_DIGEST_TEST_POSTGRES_URL"])

pytestmark = pytest.mark.skipif(
    not os.getenv("JOB_DIGEST_TEST_POSTGRES_URL"),
    reason="JOB_DIGEST_TEST_POSTGRES_URL is unset",
)


def _alembic_config(database_url: str) -> Config:
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    return alembic_cfg


def _delete_all_rows(database_url: str) -> None:
    """Empty the tables so a downgrade never has to narrow stored values."""
    engine = create_engine(database_url)
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    engine.dispose()


@pytest.fixture
def store() -> Iterator[SQLAlchemyStore]:
    database_url = os.environ["JOB_DIGEST_TEST_POSTGRES_URL"]
    os.environ["DATABASE_URL"] = database_url
    alembic_cfg = _alembic_config(database_url)
    command.upgrade(alembic_cfg, "head")
    _delete_all_rows(database_url)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    db_store = SQLAlchemyStore(Settings.from_env())
    yield db_store
    db_store.close()
    _delete_all_rows(database_url)
    command.downgrade(alembic_cfg, "base")


def test_postgres_upgrade_head() -> None:
    from sqlalchemy import inspect

    database_url = os.environ["JOB_DIGEST_TEST_POSTGRES_URL"]
    os.environ["DATABASE_URL"] = database_url
    alembic_cfg = _alembic_config(database_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    assert "jobs" in tables
    assert "job_evaluations" in tables
    assert "sent_history" in tables
    assert "runs" in tables
    assert "job_status" in tables
    assert "job_status_history" in tables
    assert "job_verdicts" in tables
    assert "profile_job_matches" in tables
    assert "fill_attempts" in tables
    for table in ("job_evaluations", "sent_history"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert "profile_id" in columns
        pk = inspector.get_pk_constraint(table)
        assert pk["constrained_columns"] == ["user_id", "profile_id", "job_id"]
    engine.dispose()


def test_job_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_job_round_trip(store, sample_job)


def test_batch_upsert_stores_every_job(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_batch_upsert_stores_every_job(store, sample_job)


def test_batch_upsert_isolates_a_rejected_row(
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
            "pay_min": 3_000_000_000,
        }
    )
    good_b = sample_job.model_copy(
        update={
            "source_job_id": "good-b",
            "source_url": "https://example.test/jobs/good-b",
        }
    )

    result = store.upsert_jobs([good_a, bad, good_b])

    assert store.get_job("himalayas", "good-a") is not None
    assert store.get_job("himalayas", "good-b") is not None
    assert store.get_job("himalayas", "bad-row") is None
    assert result.stored == 2
    assert len(result.failures) == 1
    assert result.failures[0].source_job_id == "bad-row"
    assert result.failures[0].reason


def test_long_source_job_id_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    long_id = "https://example.test/jobs/" + ("a" * 120)
    job = sample_job.model_copy(
        update={"source_job_id": long_id, "source_url": long_id}
    )
    store.upsert_jobs([job])
    retrieved = store.get_job(job.source, long_id)
    assert retrieved is not None
    assert retrieved.source_job_id == long_id


def test_evaluation_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_evaluation_round_trip(store, sample_job, sample_evaluation)


def test_batch_evaluation_upsert(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_batch_evaluation_upsert(store, sample_job, sample_evaluation)


def test_sent_history_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    assert_sent_history_round_trip(store, sample_job, sample_sent_record)


def test_add_sent_many_is_idempotent(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    assert_add_sent_many_is_idempotent(store, sample_job, sample_sent_record)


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
