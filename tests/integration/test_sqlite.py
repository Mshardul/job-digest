"""Integration tests for SQLite storage."""

from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime

import pytest

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, RunRecord, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore


@pytest.fixture
def temp_db() -> str:
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    yield f"sqlite:///{db_path}"
    os.unlink(db_path)


@pytest.fixture
def store(temp_db: str) -> SQLAlchemyStore:
    os.environ["DATABASE_URL"] = temp_db
    settings = Settings.from_env()
    store = SQLAlchemyStore(settings)
    yield store
    store.close()


@pytest.fixture
def sample_job() -> Job:
    return Job(
        source="himalayas",
        source_job_id="12345",
        source_url="https://himalayas.app/jobs/12345",
        apply_url="https://himalayas.app/apply/12345",
        title="Senior Backend Engineer",
        title_normalized="senior backend engineer",
        company="Acme Corp",
        company_normalized="acme corp",
        employment_type="Full-time",
        seniority="Senior",
        regions=["Worldwide"],
        timezone_restriction=None,
        pay_min=120000,
        pay_max=150000,
        currency="USD",
        pay_period="year",
        pay_raw="$120k-$150k/year",
        posted_at=datetime(2024, 1, 15, 10, 30, 0, tzinfo=UTC),
        first_seen_at=datetime(2024, 1, 16, 8, 0, 0, tzinfo=UTC),
        last_seen_at=datetime(2024, 1, 16, 8, 0, 0, tzinfo=UTC),
        description="We are looking for a senior backend engineer...",
        tags=["python", "go", "aws"],
        also_on=[],
    )


@pytest.fixture
def sample_evaluation() -> JobEvaluation:
    return JobEvaluation(
        user_id="test-user",
        job_id=1,
        status="eligible_not_sent",
        fit=75,
        score=85,
        score_breakdown={"role_fit": 30, "skills_fit": 35, "completeness": 20},
        matched_skills=[{"name": "Python", "weight": 10, "factor": 1.0}],
        exclusion_reason=None,
        region_source="structured",
        profile_version=1,
        evaluated_at=datetime(2024, 1, 16, 9, 0, 0, tzinfo=UTC),
    )


@pytest.fixture
def sample_sent_record() -> SentRecord:
    return SentRecord(
        user_id="test-user",
        job_id=1,
        sent_at=datetime(2024, 1, 16, 9, 30, 0, tzinfo=UTC),
        run_id=1,
    )


@pytest.fixture
def sample_run() -> RunRecord:
    return RunRecord(
        id=None,
        started_at=datetime(2024, 1, 16, 8, 0, 0, tzinfo=UTC),
        ended_at=None,
        outcome="running",
        source_stats={},
        funnel={},
        status_counts={},
    )


def test_migrate_fresh_database(temp_db: str) -> None:
    os.environ["DATABASE_URL"] = temp_db
    settings = Settings.from_env()
    store = SQLAlchemyStore(settings)
    store.close()

    from sqlalchemy import create_engine, inspect

    engine = create_engine(temp_db)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    assert "jobs" in tables
    assert "job_evaluations" in tables
    assert "sent_history" in tables
    assert "runs" in tables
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


def test_evaluation_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_evaluation: JobEvaluation
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None

    eval_with_job_id = JobEvaluation(
        user_id=sample_evaluation.user_id,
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
    retrieved = store.get_evaluation(eval_with_job_id.user_id, eval_with_job_id.job_id)

    assert retrieved is not None
    assert retrieved.user_id == eval_with_job_id.user_id
    assert retrieved.job_id == eval_with_job_id.job_id
    assert retrieved.status == eval_with_job_id.status
    assert retrieved.fit == eval_with_job_id.fit
    assert retrieved.score == eval_with_job_id.score
    assert retrieved.score_breakdown == eval_with_job_id.score_breakdown
    assert retrieved.matched_skills == eval_with_job_id.matched_skills
    assert retrieved.evaluated_at.tzinfo is not None


def test_sent_history_round_trip(
    store: SQLAlchemyStore, sample_job: Job, sample_sent_record: SentRecord
) -> None:
    store.upsert_jobs([sample_job])
    job = store.get_job(sample_job.source, sample_job.source_job_id)
    assert job is not None

    sent_with_job_id = SentRecord(
        user_id=sample_sent_record.user_id,
        job_id=job.id,
        sent_at=sample_sent_record.sent_at,
        run_id=sample_sent_record.run_id,
    )

    store.add_sent(sent_with_job_id)
    assert store.has_been_sent(sent_with_job_id.user_id, sent_with_job_id.job_id)
    assert not store.has_been_sent("other-user", sent_with_job_id.job_id)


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
        store.get_jobs_for_evaluation("test-user", datetime(2024, 1, 1, tzinfo=UTC), 30)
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

    e1 = store.get_evaluation("user-1", job.id)
    e2 = store.get_evaluation("user-2", job.id)
    assert e1 is not None
    assert e2 is not None
    assert e1.user_id == "user-1"
    assert e2.user_id == "user-2"
    assert e1.status == "eligible_not_sent"
    assert e2.status == "sent"
