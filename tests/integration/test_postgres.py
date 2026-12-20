"""Integration tests for Postgres storage."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from tests.integration.storage_contract import (
    assert_evaluation_round_trip,
    assert_evaluations_are_separate_per_profile,
    assert_job_round_trip,
    assert_same_job_can_be_sent_to_two_profiles,
    assert_sent_history_round_trip,
    assert_sent_job_ids_per_profile,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("JOB_DIGEST_TEST_POSTGRES_URL"),
    reason="JOB_DIGEST_TEST_POSTGRES_URL is unset",
)


def _alembic_config(database_url: str) -> Config:
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    return alembic_cfg


@pytest.fixture
def store() -> Iterator[SQLAlchemyStore]:
    database_url = os.environ["JOB_DIGEST_TEST_POSTGRES_URL"]
    os.environ["DATABASE_URL"] = database_url
    alembic_cfg = _alembic_config(database_url)
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    db_store = SQLAlchemyStore(Settings.from_env())
    yield db_store
    db_store.close()
    command.downgrade(alembic_cfg, "base")


def test_postgres_upgrade_head() -> None:
    from sqlalchemy import create_engine, inspect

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
    for table in ("job_evaluations", "sent_history"):
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert "profile_id" in columns
        pk = inspector.get_pk_constraint(table)
        assert pk["constrained_columns"] == ["user_id", "profile_id", "job_id"]
    engine.dispose()


def test_job_round_trip(store: SQLAlchemyStore, sample_job: Job) -> None:
    assert_job_round_trip(store, sample_job)


def test_evaluation_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    assert_evaluation_round_trip(store, sample_job, sample_evaluation)


def test_sent_history_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    assert_sent_history_round_trip(store, sample_job, sample_sent_record)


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
