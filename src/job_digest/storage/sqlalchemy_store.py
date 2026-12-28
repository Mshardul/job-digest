"""SQLAlchemy storage implementation for Job Digest."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import (
    DuplicateRow,
    JobEvaluation,
    JobStoreFailure,
    RunRecord,
    SentRecord,
    SentRow,
    TrackStatus,
    UpsertJobsResult,
    Verdict,
)
from job_digest.storage.connection import (
    create_engine_with_retry,
    maybe_warmup,
    session_scope,
)
from job_digest.storage.schema import ensure_schema
from job_digest.storage.tables import (
    JobEvaluationTable,
    JobStatusHistoryTable,
    JobStatusTable,
    JobTable,
    JobVerdictTable,
    ProfileJobMatchTable,
    RunTable,
    SentHistoryTable,
    utc_now,
)


class SQLAlchemyStore:
    def __init__(self, settings: Settings, *, migrate: bool = False) -> None:
        self._settings = settings
        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL not set")
        self._engine = create_engine_with_retry(database_url)
        maybe_warmup(self._engine, settings)
        if migrate:
            ensure_schema(database_url)

    def upsert_jobs(self, jobs: Iterable[Job]) -> UpsertJobsResult:
        batch = _dedupe_jobs(list(jobs))
        if not batch:
            return UpsertJobsResult(stored=0, failures=[])
        try:
            self._write_job_batch(batch)
            return UpsertJobsResult(stored=len(batch), failures=[])
        except Exception:
            stored = 0
            failures: list[JobStoreFailure] = []
            for job in batch:
                try:
                    self._write_job_batch([job])
                    stored += 1
                except Exception as exc:
                    failures.append(
                        JobStoreFailure(
                            source=job.source,
                            source_job_id=job.source_job_id,
                            reason=_store_reason(exc),
                        )
                    )
            return UpsertJobsResult(stored=stored, failures=failures)

    def _write_job_batch(self, jobs: list[Job]) -> None:
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(JobTable).where(
                        JobTable.source.in_({job.source for job in jobs}),
                        JobTable.source_job_id.in_({job.source_job_id for job in jobs}),
                    )
                )
                .scalars()
                .all()
            )
            existing = {(row.source, row.source_job_id): row for row in rows}
            for job in jobs:
                row = existing.get((job.source, job.source_job_id))
                if row is None:
                    session.add(_job_to_row(job))
                else:
                    _update_job_row(row, job)

    def known_source_job_ids(self, source: str) -> set[str]:
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(JobTable.source_job_id).where(JobTable.source == source)
            ).scalars()
            return set(rows)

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

    def find_job(self, ref: str) -> Job | None:
        ref = ref.strip()
        if not ref:
            return None
        with session_scope(self._engine) as session:  # type: Session
            condition = or_(
                JobTable.source_url == ref,
                JobTable.apply_url == ref,
                JobTable.source_job_id == ref,
            )
            if ref.isdigit() and len(ref) <= 9:
                condition = or_(condition, JobTable.id == int(ref))
            row = (
                session.execute(select(JobTable).where(condition).limit(1))
                .scalars()
                .first()
            )
            return None if row is None else self._row_to_job(row)

    def get_jobs_for_evaluation(
        self, user_id: str, profile_id: str, since: datetime
    ) -> Iterable[Job]:
        with session_scope(self._engine) as session:  # type: Session
            linked = session.execute(
                select(ProfileJobMatchTable.job_id).where(
                    ProfileJobMatchTable.user_id == user_id,
                    ProfileJobMatchTable.profile_id == profile_id,
                )
            ).first()
            query = select(JobTable).where(JobTable.posted_at >= since)
            if linked is not None:
                query = query.join(
                    ProfileJobMatchTable,
                    ProfileJobMatchTable.job_id == JobTable.id,
                ).where(
                    ProfileJobMatchTable.user_id == user_id,
                    ProfileJobMatchTable.profile_id == profile_id,
                )
            rows = session.execute(query).scalars().all()
            return [self._row_to_job(row) for row in rows]

    def get_jobs_posted_since(self, since: datetime) -> list[Job]:
        with session_scope(self._engine) as session:  # type: Session
            query = select(JobTable).where(JobTable.posted_at >= since)
            rows = session.execute(query).scalars().all()
            return [self._row_to_job(row) for row in rows]

    def duplicate_rows(self) -> list[DuplicateRow]:
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(
                    JobTable.id,
                    JobTable.company_normalized,
                    JobTable.title,
                    JobTable.posted_at,
                    JobTable.first_seen_at,
                    JobTable.duplicate_of,
                )
            ).all()
            return [
                DuplicateRow(
                    id=row.id,
                    company_normalized=row.company_normalized,
                    title=row.title,
                    posted_at=self._ensure_utc(row.posted_at),
                    first_seen_at=self._ensure_utc(row.first_seen_at),
                    duplicate_of=row.duplicate_of,
                )
                for row in rows
            ]

    def set_duplicate_of(self, changes: Mapping[int, int | None]) -> None:
        if not changes:
            return
        with session_scope(self._engine) as session:  # type: Session
            session.execute(
                update(JobTable),
                [
                    {"id": job_id, "duplicate_of": original}
                    for job_id, original in changes.items()
                ],
            )

    def sent_group_ids(self, user_id: str, profile_id: str) -> set[int]:
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(func.coalesce(JobTable.duplicate_of, JobTable.id))
                .join(SentHistoryTable, SentHistoryTable.job_id == JobTable.id)
                .where(
                    SentHistoryTable.user_id == user_id,
                    SentHistoryTable.profile_id == profile_id,
                )
            ).scalars()
            return set(rows)

    def sent_titles_since(
        self, user_id: str, profile_id: str, since: datetime
    ) -> set[tuple[str, str]]:
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(JobTable.company_normalized, JobTable.title)
                .join(SentHistoryTable, SentHistoryTable.job_id == JobTable.id)
                .where(
                    SentHistoryTable.user_id == user_id,
                    SentHistoryTable.profile_id == profile_id,
                    SentHistoryTable.sent_at >= since,
                )
            ).all()
            return {(row[0], row[1]) for row in rows}

    def job_ids_by_source_ids(
        self, source: str, source_job_ids: Iterable[str]
    ) -> dict[str, int]:
        ids = list(source_job_ids)
        if not ids:
            return {}
        with session_scope(self._engine) as session:  # type: Session
            rows = session.execute(
                select(JobTable.source_job_id, JobTable.id).where(
                    JobTable.source == source,
                    JobTable.source_job_id.in_(ids),
                )
            ).all()
            return {source_job_id: job_id for source_job_id, job_id in rows}

    def link_profile_jobs(
        self,
        user_id: str,
        profile_id: str,
        job_ids: Iterable[int],
        seen_at: datetime,
    ) -> None:
        ids = list(job_ids)
        if not ids:
            return
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(ProfileJobMatchTable).where(
                        ProfileJobMatchTable.user_id == user_id,
                        ProfileJobMatchTable.profile_id == profile_id,
                        ProfileJobMatchTable.job_id.in_(ids),
                    )
                )
                .scalars()
                .all()
            )
            existing = {row.job_id: row for row in rows}
            for job_id in ids:
                row = existing.get(job_id)
                if row is None:
                    session.add(
                        ProfileJobMatchTable(
                            user_id=user_id,
                            profile_id=profile_id,
                            job_id=job_id,
                            last_seen_at=seen_at,
                        )
                    )
                else:
                    row.last_seen_at = seen_at

    def profile_job_match(
        self, user_id: str, profile_id: str, job_id: int
    ) -> tuple[int | None, str | None]:
        with session_scope(self._engine) as session:  # type: Session
            row = session.execute(
                select(ProfileJobMatchTable).where(
                    ProfileJobMatchTable.user_id == user_id,
                    ProfileJobMatchTable.profile_id == profile_id,
                    ProfileJobMatchTable.job_id == job_id,
                )
            ).scalar_one_or_none()
            if row is None:
                return None, None
            return row.profile_version, row.job_fingerprint

    def profile_job_matches(
        self, user_id: str, profile_id: str, job_ids: Iterable[int]
    ) -> dict[int, tuple[int | None, str | None]]:
        ids = list(job_ids)
        if not ids:
            return {}
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(ProfileJobMatchTable).where(
                        ProfileJobMatchTable.user_id == user_id,
                        ProfileJobMatchTable.profile_id == profile_id,
                        ProfileJobMatchTable.job_id.in_(ids),
                    )
                )
                .scalars()
                .all()
            )
            return {
                row.job_id: (row.profile_version, row.job_fingerprint) for row in rows
            }

    def mark_profile_job_evaluated(
        self,
        user_id: str,
        profile_id: str,
        job_id: int,
        profile_version: int,
        fingerprint: str,
        evaluated_at: datetime,
    ) -> None:
        self.mark_profile_jobs_evaluated(
            user_id,
            profile_id,
            [(job_id, profile_version, fingerprint, evaluated_at)],
        )

    def mark_profile_jobs_evaluated(
        self,
        user_id: str,
        profile_id: str,
        rows: Iterable[tuple[int, int, str, datetime]],
    ) -> None:
        batch = list(rows)
        if not batch:
            return
        ids = [job_id for job_id, _version, _fingerprint, _evaluated_at in batch]
        with session_scope(self._engine) as session:  # type: Session
            existing = (
                session.execute(
                    select(ProfileJobMatchTable).where(
                        ProfileJobMatchTable.user_id == user_id,
                        ProfileJobMatchTable.profile_id == profile_id,
                        ProfileJobMatchTable.job_id.in_(ids),
                    )
                )
                .scalars()
                .all()
            )
            by_id = {row.job_id: row for row in existing}
            for job_id, profile_version, fingerprint, evaluated_at in batch:
                row = by_id.get(job_id)
                if row is None:
                    continue
                row.profile_version = profile_version
                row.job_fingerprint = fingerprint
                row.evaluated_at = evaluated_at

    def upsert_evaluations(self, evaluations: Iterable[JobEvaluation]) -> None:
        batch = list(evaluations)
        if not batch:
            return
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(JobEvaluationTable).where(
                        JobEvaluationTable.job_id.in_(
                            {evaluation.job_id for evaluation in batch}
                        )
                    )
                )
                .scalars()
                .all()
            )
            existing = {(row.user_id, row.profile_id, row.job_id): row for row in rows}
            for evaluation in batch:
                row = existing.get(
                    (evaluation.user_id, evaluation.profile_id, evaluation.job_id)
                )
                if row is None:
                    session.add(_evaluation_to_row(evaluation))
                else:
                    _update_evaluation_row(row, evaluation)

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
            return self._row_to_evaluation(row)

    def get_evaluations(
        self, user_id: str, profile_id: str, job_ids: Iterable[int]
    ) -> dict[int, JobEvaluation]:
        ids = list(job_ids)
        if not ids:
            return {}
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(JobEvaluationTable).where(
                        JobEvaluationTable.user_id == user_id,
                        JobEvaluationTable.profile_id == profile_id,
                        JobEvaluationTable.job_id.in_(ids),
                    )
                )
                .scalars()
                .all()
            )
            return {row.job_id: self._row_to_evaluation(row) for row in rows}

    def _row_to_evaluation(self, row: JobEvaluationTable) -> JobEvaluation:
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
        self.add_sent_many([record])

    def add_sent_many(self, records: Iterable[SentRecord]) -> None:
        batch = list(records)
        if not batch:
            return
        with session_scope(self._engine) as session:  # type: Session
            rows = (
                session.execute(
                    select(SentHistoryTable).where(
                        SentHistoryTable.job_id.in_({record.job_id for record in batch})
                    )
                )
                .scalars()
                .all()
            )
            existing = {(row.user_id, row.profile_id, row.job_id) for row in rows}
            for record in batch:
                key = (record.user_id, record.profile_id, record.job_id)
                if key in existing:
                    continue
                session.add(
                    SentHistoryTable(
                        user_id=record.user_id,
                        profile_id=record.profile_id,
                        job_id=record.job_id,
                        sent_at=record.sent_at,
                        run_id=record.run_id,
                    )
                )
                existing.add(key)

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

    def sent_rows(self, user_id: str, job_id: int | None = None) -> list[SentRow]:
        sent, job = SentHistoryTable, JobTable
        evaluation, verdict, state = (
            JobEvaluationTable,
            JobVerdictTable,
            JobStatusTable,
        )
        history = JobStatusHistoryTable
        # The latest application wins.
        applied_at = (
            select(history.changed_at)
            .where(
                history.user_id == sent.user_id,
                history.job_id == sent.job_id,
                history.status == "applied",
            )
            .order_by(history.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        # One query, and only the job columns a row shows: a hosted database
        # makes every round trip and every description cost time.
        query = (
            select(
                sent.profile_id,
                sent.job_id,
                sent.sent_at,
                job.title,
                job.company,
                job.apply_url,
                evaluation,
                verdict.verdict,
                state.status,
                state.note,
                applied_at.label("applied_at"),
            )
            .join(job, job.id == sent.job_id)
            .outerjoin(
                evaluation,
                and_(
                    evaluation.user_id == sent.user_id,
                    evaluation.profile_id == sent.profile_id,
                    evaluation.job_id == sent.job_id,
                ),
            )
            .outerjoin(
                verdict,
                and_(
                    verdict.user_id == sent.user_id,
                    verdict.profile_id == sent.profile_id,
                    verdict.job_id == sent.job_id,
                ),
            )
            .outerjoin(
                state,
                and_(state.user_id == sent.user_id, state.job_id == sent.job_id),
            )
            .where(sent.user_id == user_id)
            .order_by(sent.sent_at.desc(), job.id.desc())
        )
        if job_id is not None:
            query = query.where(sent.job_id == job_id)
        with session_scope(self._engine) as session:  # type: Session
            return [self._sent_row(user_id, row) for row in session.execute(query)]

    def _sent_row(self, user_id: str, row: Any) -> SentRow:
        evaluation: JobEvaluationTable | None = row.JobEvaluationTable
        # Older runs overwrote sent jobs with an empty, zero evaluation.
        if evaluation is not None and not evaluation.score_breakdown:
            evaluation = None
        values: dict[str, Any] = {
            "user_id": user_id,
            "profile_id": row.profile_id,
            "job_id": row.job_id,
            "sent_at": self._ensure_utc(row.sent_at),
            "title": row.title,
            "company": row.company,
            "apply_url": row.apply_url,
            "score": None,
            "matched_tier": None,
            "skills": [],
            "verdict": row.verdict,
            "status": row.status or "new",
            "note": row.note or "",
            "applied_at": (
                self._ensure_utc(row.applied_at) if row.applied_at else None
            ),
        }
        if evaluation is not None:
            values.update(
                score=evaluation.score,
                matched_tier=evaluation.score_breakdown.get("matched_tier"),
                skills=[
                    str(item["name"])
                    for item in evaluation.matched_skills
                    if item.get("name")
                ],
                breakdown=evaluation.score_breakdown,
                profile_version=evaluation.profile_version,
                evaluated_at=self._ensure_utc(evaluation.evaluated_at),
            )
        return SentRow.model_validate(values)

    def set_verdict(
        self,
        user_id: str,
        profile_id: str,
        job_id: int,
        verdict: Verdict | None,
        at: datetime,
    ) -> None:
        self.set_verdicts([(user_id, profile_id, job_id)], verdict, at)

    def set_verdicts(
        self,
        keys: Sequence[tuple[str, str, int]],
        verdict: Verdict | None,
        at: datetime,
    ) -> None:
        with session_scope(self._engine) as session:  # type: Session
            for key in keys:
                self._judge(session, *key, verdict, at)

    def _judge(
        self,
        session: Session,
        user_id: str,
        profile_id: str,
        job_id: int,
        verdict: Verdict | None,
        at: datetime,
    ) -> None:
        row = session.get(JobVerdictTable, (user_id, profile_id, job_id))
        if verdict is None:
            if row:
                session.delete(row)
        elif row:
            row.verdict = verdict
            row.updated_at = at
        else:
            session.add(
                JobVerdictTable(
                    user_id=user_id,
                    profile_id=profile_id,
                    job_id=job_id,
                    verdict=verdict,
                    updated_at=at,
                )
            )

    def set_tracking(
        self,
        user_id: str,
        job_id: int,
        status: TrackStatus | None,
        note: str | None,
        at: datetime,
    ) -> None:
        with session_scope(self._engine) as session:  # type: Session
            self._track(session, user_id, job_id, status, note, at)

    def set_statuses(
        self, jobs: Sequence[tuple[str, int]], status: TrackStatus, at: datetime
    ) -> None:
        with session_scope(self._engine) as session:  # type: Session
            for user_id, job_id in jobs:
                self._track(session, user_id, job_id, status, None, at)

    def _track(
        self,
        session: Session,
        user_id: str,
        job_id: int,
        status: TrackStatus | None,
        note: str | None,
        at: datetime,
    ) -> None:
        row = session.get(JobStatusTable, (user_id, job_id))
        previous = row.status if row else "new"
        status = status or cast(TrackStatus, previous)
        if note is None:
            note = row.note if row else ""
        if row:
            row.status = status
            row.note = note
            row.updated_at = at
        else:
            session.add(
                JobStatusTable(
                    user_id=user_id,
                    job_id=job_id,
                    status=status,
                    note=note,
                    updated_at=at,
                )
            )
        if status != previous:
            session.add(
                JobStatusHistoryTable(
                    user_id=user_id,
                    job_id=job_id,
                    status=status,
                    changed_at=at,
                )
            )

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
            duplicate_of=row.duplicate_of,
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


def _dedupe_jobs(jobs: list[Job]) -> list[Job]:
    latest: dict[tuple[str, str], Job] = {}
    for job in jobs:
        latest[(job.source, job.source_job_id)] = job
    return list(latest.values())


def _store_reason(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    detail = str(orig if orig is not None else exc).splitlines()[0]
    if not detail:
        return exc.__class__.__name__
    return f"{exc.__class__.__name__}: {detail}"[:240]


def _update_job_row(row: JobTable, job: Job) -> None:
    row.source_url = job.source_url
    row.apply_url = job.apply_url
    row.title = job.title
    row.title_normalized = job.title_normalized
    row.company = job.company
    row.company_normalized = job.company_normalized
    row.employment_type = job.employment_type
    row.seniority = job.seniority
    row.regions = job.regions
    row.timezone_restriction = job.timezone_restriction
    row.pay_min = job.pay_min
    row.pay_max = job.pay_max
    row.currency = job.currency
    row.pay_period = job.pay_period
    row.pay_raw = job.pay_raw
    row.posted_at = job.posted_at
    row.last_seen_at = job.last_seen_at
    row.description = job.description
    row.tags = job.tags
    row.also_on = job.also_on


def _update_evaluation_row(row: JobEvaluationTable, evaluation: JobEvaluation) -> None:
    row.status = evaluation.status
    row.fit = evaluation.fit
    row.score = evaluation.score
    row.score_breakdown = evaluation.score_breakdown
    row.matched_skills = evaluation.matched_skills
    row.exclusion_reason = evaluation.exclusion_reason
    row.region_source = evaluation.region_source
    row.profile_version = evaluation.profile_version
    row.evaluated_at = evaluation.evaluated_at


def _evaluation_to_row(evaluation: JobEvaluation) -> JobEvaluationTable:
    return JobEvaluationTable(
        user_id=evaluation.user_id,
        profile_id=evaluation.profile_id,
        job_id=evaluation.job_id,
        status=evaluation.status,
        fit=evaluation.fit,
        score=evaluation.score,
        score_breakdown=evaluation.score_breakdown,
        matched_skills=evaluation.matched_skills,
        exclusion_reason=evaluation.exclusion_reason,
        region_source=evaluation.region_source,
        profile_version=evaluation.profile_version,
        evaluated_at=evaluation.evaluated_at,
    )


def _job_to_row(job: Job) -> JobTable:
    return JobTable(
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
