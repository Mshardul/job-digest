"""SQLAlchemy table definitions for Job Digest."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class JobTable(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_job_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    apply_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    title_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    company: Mapped[str] = mapped_column(Text, nullable=False)
    company_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    employment_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    seniority: Mapped[str | None] = mapped_column(Text, nullable=True)
    regions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    timezone_restriction: Mapped[str | None] = mapped_column(Text, nullable=True)
    pay_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pay_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(Text, nullable=True)
    pay_period: Mapped[str | None] = mapped_column(Text, nullable=True)
    pay_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    also_on: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    duplicate_of: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", name="fk_jobs_duplicate_of"), nullable=True
    )

    __table_args__ = (
        Index("ix_jobs_duplicate_of", "duplicate_of"),
        UniqueConstraint("source", "source_job_id", name="uq_job_source_source_job_id"),
        Index("ix_jobs_company_title", "company_normalized", "title_normalized"),
        Index("ix_jobs_posted_at", "posted_at"),
        Index("ix_jobs_last_seen_at", "last_seen_at"),
    )


class ProfileJobMatchTable(Base):
    __tablename__ = "profile_job_matches"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("jobs.id", name="fk_profile_job_matches_job_id"),
        primary_key=True,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    profile_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    job_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class JobEvaluationTable(Base):
    __tablename__ = "job_evaluations"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("jobs.id", name="fk_job_evaluations_job_id"),
        primary_key=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    fit: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    matched_skills: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    exclusion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    region_source: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class SentHistoryTable(Base):
    __tablename__ = "sent_history"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", name="fk_sent_history_job_id"), primary_key=True
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)


class JobStatusTable(Base):
    __tablename__ = "job_status"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", name="fk_job_status_job_id"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class JobStatusHistoryTable(Base):
    __tablename__ = "job_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("jobs.id", name="fk_job_status_history_job_id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (Index("ix_job_status_history_job", "user_id", "job_id"),)


class JobVerdictTable(Base):
    __tablename__ = "job_verdicts"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", name="fk_job_verdicts_job_id"), primary_key=True
    )
    verdict: Mapped[str] = mapped_column(String(8), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class RunTable(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    source_stats: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    funnel: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status_counts: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )


class FillAttemptTable(Base):
    """One Wingman fill run of one job; holds counts and keys, never form text."""

    __tablename__ = "fill_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(64), nullable=False)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", name="fk_fill_attempts_job_id"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(String(32), nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    live: Mapped[bool] = mapped_column(Boolean, nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    humanizer: Mapped[str | None] = mapped_column(String(32), nullable=True)
    seed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fields_match: Mapped[int] = mapped_column(Integer, nullable=False)
    fields_unsure: Mapped[int] = mapped_column(Integer, nullable=False)
    fields_no_match: Mapped[int] = mapped_column(Integer, nullable=False)
    blockers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    __table_args__ = (
        Index("ix_fill_attempts_job", "user_id", "profile_id", "job_id"),
        Index("ix_fill_attempts_host", "host"),
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
