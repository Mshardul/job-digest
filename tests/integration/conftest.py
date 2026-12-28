"""Shared fixtures for storage integration tests."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, RunRecord, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore


@pytest.fixture
def temp_db() -> Iterator[str]:
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as handle:
        db_path = handle.name
    yield f"sqlite:///{db_path}"
    os.unlink(db_path)


@pytest.fixture
def store(temp_db: str) -> Iterator[SQLAlchemyStore]:
    os.environ["DATABASE_URL"] = temp_db
    settings = Settings.from_env()
    db_store = SQLAlchemyStore(settings, migrate=True)
    yield db_store
    db_store.close()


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
        profile_id="backend-lead",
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
        profile_id="backend-lead",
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
