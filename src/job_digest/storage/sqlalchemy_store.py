"""SQLAlchemy storage implementation for Job Digest."""

from __future__ import annotations

import os
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import (
    JobEvaluation,
    RunRecord,
    SentRecord,
)
from job_digest.storage.connection import (
    create_engine_with_retry,
    maybe_warmup,
    session_scope,
)
from job_digest.storage.schema import ensure_schema
from job_digest.storage.tables import (
    JobEvaluationTable,
    JobTable,
    RunTable,
    SentHistoryTable,
    utc_now,
)


class SQLAlchemyStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL not set")
        self._engine = create_engine_with_retry(database_url)
        maybe_warmup(self._engine, settings)
        ensure_schema(database_url)

    def upsert_jobs(self, jobs: Iterable[Job]) -> None:
        with session_scope(self._engine) as session:  # type: Session
            for job in jobs:
                existing = session.execute(
                    select(JobTable).where(
                        JobTable.source == job.source,
                        JobTable.source_job_id == job.source_job_id,
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.source_url = job.source_url
                    existing.apply_url = job.apply_url
                    existing.title = job.title
                    existing.title_normalized = job.title_normalized
                    existing.company = job.company
                    existing.company_normalized = job.company_normalized
                    existing.employment_type = job.employment_type
                    existing.seniority = job.seniority
                    existing.regions = job.regions
                    existing.timezone_restriction = job.timezone_restriction
                    existing.pay_min = job.pay_min
                    existing.pay_max = job.pay_max
                    existing.currency = job.currency
                    existing.pay_period = job.pay_period
                    existing.pay_raw = job.pay_raw
                    existing.posted_at = job.posted_at
                    existing.last_seen_at = job.last_seen_at
                    existing.description = job.description
                    existing.tags = job.tags
                    existing.also_on = job.also_on
                else:
                    new_job = JobTable(
                        source=job.source,
                        source_job_id=job.source_job_id,
                        source_url=job.source_url,
                        apply_url=job.apply_url,
                        title=job.title,
                        title_normalized=job.title_normalized,
                        company=job.company,
                        company_normalized=job.company_normalized,
                        employment_type=job.employment_type,
                        seniority=job.seniority,
                        regions=job.regions,
                        timezone_restriction=job.timezone_restriction,
                        pay_min=job.pay_min,
                        pay_max=job.pay_max,
                        currency=job.currency,
                        pay_period=job.pay_period,
                        pay_raw=job.pay_raw,
                        posted_at=job.posted_at,
                        first_seen_at=job.first_seen_at,
                        last_seen_at=job.last_seen_at,
                        description=job.description,
                        tags=job.tags,
                        also_on=job.also_on,
                    )
                    session.add(new_job)

    def get_job(self, source: str, source_job_id: str) -> Job | None:
        with session_scope(self._engine) as session:  # type: Session
            row = session.execute(
                select(JobTable).where(
                    JobTable.source == source,
                    JobTable.source_job_id == source_job_id,
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return self._row_to_job(row)

    def get_jobs_for_evaluation(
        self, user_id: str, profile_id: str, since: datetime, max_age_days: int
    ) -> Iterable[Job]:
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(JobTable).where(
                        JobTable.posted_at >= since,
                    )
                )
                .scalars()
                .all()
            )
            return [self._row_to_job(row) for row in rows]

    def upsert_evaluations(self, evaluations: Iterable[JobEvaluation]) -> None:
        with session_scope(self._engine) as session:  # type: Session
            for eval in evaluations:
                existing = session.execute(
                    select(JobEvaluationTable).where(
                        JobEvaluationTable.user_id == eval.user_id,
                        JobEvaluationTable.profile_id == eval.profile_id,
                        JobEvaluationTable.job_id == eval.job_id,
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.status = eval.status
                    existing.fit = eval.fit
                    existing.score = eval.score
                    existing.score_breakdown = eval.score_breakdown
                    existing.matched_skills = eval.matched_skills
                    existing.exclusion_reason = eval.exclusion_reason
                    existing.region_source = eval.region_source
                    existing.profile_version = eval.profile_version
                    existing.evaluated_at = eval.evaluated_at
                else:
                    new_eval = JobEvaluationTable(
                        user_id=eval.user_id,
                        profile_id=eval.profile_id,
                        job_id=eval.job_id,
                        status=eval.status,
                        fit=eval.fit,
                        score=eval.score,
                        score_breakdown=eval.score_breakdown,
                        matched_skills=eval.matched_skills,
                        exclusion_reason=eval.exclusion_reason,
                        region_source=eval.region_source,
                        profile_version=eval.profile_version,
                        evaluated_at=eval.evaluated_at,
                    )
                    session.add(new_eval)

    def get_evaluation(
        self, user_id: str, profile_id: str, job_id: int
    ) -> JobEvaluation | None:
        with session_scope(self._engine) as session:  # type: Session
            row = session.execute(
                select(JobEvaluationTable).where(
                    JobEvaluationTable.user_id == user_id,
                    JobEvaluationTable.profile_id == profile_id,
                    JobEvaluationTable.job_id == job_id,
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return JobEvaluation(
                user_id=row.user_id,
                profile_id=row.profile_id,
                job_id=row.job_id,
                status=row.status,  # type: ignore[arg-type]
                fit=row.fit,
                score=row.score,
                score_breakdown=row.score_breakdown,
                matched_skills=row.matched_skills,
                exclusion_reason=row.exclusion_reason,
                region_source=row.region_source,
                profile_version=row.profile_version,
                evaluated_at=self._ensure_utc(row.evaluated_at),
            )

    def add_sent(self, record: SentRecord) -> None:
        with session_scope(self._engine) as session:  # type: Session
            sent = SentHistoryTable(
                user_id=record.user_id,
                profile_id=record.profile_id,
                job_id=record.job_id,
                sent_at=record.sent_at,
                run_id=record.run_id,
            )
            session.add(sent)

    def has_been_sent(self, user_id: str, profile_id: str, job_id: int) -> bool:
        with session_scope(self._engine) as session:  # type: Session
            row = session.execute(
                select(SentHistoryTable).where(
                    SentHistoryTable.user_id == user_id,
                    SentHistoryTable.profile_id == profile_id,
                    SentHistoryTable.job_id == job_id,
                )
            ).scalar_one_or_none()
            return row is not None

    def sent_job_ids(self, user_id: str, profile_id: str) -> set[int]:
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(SentHistoryTable.job_id).where(
                    SentHistoryTable.user_id == user_id,
                    SentHistoryTable.profile_id == profile_id,
                )
            ).scalars()
            return set(rows)

    def start_run(self) -> RunRecord:
        with session_scope(self._engine) as session:  # type: Session
            run = RunTable(
                started_at=utc_now(),
                outcome="running",
                source_stats={},
                funnel={},
                status_counts={},
            )
            session.add(run)
            session.flush()
            return RunRecord(
                id=run.id,
                started_at=run.started_at,
                ended_at=run.ended_at,
                outcome=run.outcome,
                source_stats=run.source_stats,
                funnel=run.funnel,
                status_counts=run.status_counts,
            )

    def finish_run(self, run: RunRecord) -> None:
        with session_scope(self._engine) as session:  # type: Session
            row = session.get(RunTable, run.id)
            if row:
                row.ended_at = run.ended_at
                row.outcome = run.outcome
                row.source_stats = run.source_stats
                row.funnel = run.funnel
                row.status_counts = run.status_counts

    def get_recent_runs(self, limit: int) -> Iterable[RunRecord]:
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(RunTable).order_by(RunTable.started_at.desc()).limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                RunRecord(
                    id=row.id,
                    started_at=self._ensure_utc(row.started_at),
                    ended_at=self._ensure_utc(row.ended_at) if row.ended_at else None,
                    outcome=row.outcome,
                    source_stats=row.source_stats,
                    funnel=row.funnel,
                    status_counts=row.status_counts,
                )
                for row in rows
            ]

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def close(self) -> None:
        self._engine.dispose()

    def _row_to_job(self, row: JobTable) -> Job:
        from job_digest.models.job import Job as JobModel

        return JobModel(
            id=row.id,
            source=row.source,  # type: ignore[arg-type]
            source_job_id=row.source_job_id,
            source_url=row.source_url,
            apply_url=row.apply_url,
            title=row.title,
            title_normalized=row.title_normalized,
            company=row.company,
            company_normalized=row.company_normalized,
            employment_type=row.employment_type,
            seniority=row.seniority,
            regions=row.regions,
            timezone_restriction=row.timezone_restriction,
            pay_min=row.pay_min,
            pay_max=row.pay_max,
            currency=row.currency,
            pay_period=row.pay_period,  # type: ignore[arg-type]
            pay_raw=row.pay_raw,
            posted_at=row.posted_at,
            first_seen_at=row.first_seen_at,
            last_seen_at=row.last_seen_at,
            description=row.description,
            tags=row.tags,
            also_on=row.also_on,
        )
