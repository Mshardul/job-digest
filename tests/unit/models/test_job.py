"""Tests for Job model."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_digest.models.job import Job


def test_job_model_utc_timestamps() -> None:
    naive_dt = datetime(2024, 1, 15, 10, 30, 0)
    aware_dt = datetime(2024, 1, 15, 10, 30, 0, tzinfo=UTC)
    other_tz = datetime(2024, 1, 15, 10, 30, 0, tzinfo=UTC).astimezone()

    job = Job(
        source="himalayas",
        source_job_id="123",
        source_url="https://example.com/job/123",
        apply_url="https://example.com/apply/123",
        title="Backend Engineer",
        title_normalized="backend engineer",
        company="Acme Corp",
        company_normalized="acme corp",
        posted_at=naive_dt,
        first_seen_at=aware_dt,
        last_seen_at=other_tz,
    )

    assert job.posted_at.tzinfo is not None
    assert job.posted_at.utcoffset() is not None
    assert job.first_seen_at.tzinfo is not None
    assert job.last_seen_at.tzinfo is not None

    assert job.posted_at.utcoffset().total_seconds() == 0
    assert job.first_seen_at.utcoffset().total_seconds() == 0
    assert job.last_seen_at.utcoffset().total_seconds() == 0


def test_job_model_string_timestamps() -> None:
    job = Job(
        source="himalayas",
        source_job_id="123",
        source_url="https://example.com/job/123",
        apply_url="https://example.com/apply/123",
        title="Backend Engineer",
        title_normalized="backend engineer",
        company="Acme Corp",
        company_normalized="acme corp",
        posted_at="2024-01-15T10:30:00",
        first_seen_at="2024-01-15T10:30:00+00:00",
        last_seen_at="2024-01-15T10:30:00Z",
    )

    assert job.posted_at.tzinfo is not None
    assert job.posted_at.utcoffset().total_seconds() == 0


def test_job_model_invalid_source() -> None:
    with pytest.raises(ValueError):
        Job(
            source="invalid",
            source_job_id="123",
            source_url="https://example.com/job/123",
            apply_url="https://example.com/apply/123",
            title="Backend Engineer",
            title_normalized="backend engineer",
            company="Acme Corp",
            company_normalized="acme corp",
            posted_at=datetime.now(UTC),
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
        )


def test_job_model_invalid_pay_period() -> None:
    with pytest.raises(ValueError):
        Job(
            source="himalayas",
            source_job_id="123",
            source_url="https://example.com/job/123",
            apply_url="https://example.com/apply/123",
            title="Backend Engineer",
            title_normalized="backend engineer",
            company="Acme Corp",
            company_normalized="acme corp",
            posted_at=datetime.now(UTC),
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
            pay_period="invalid",
        )
