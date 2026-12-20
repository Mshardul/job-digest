"""Storage protocol for Job Digest."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from job_digest.models.job import Job


class JobEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    profile_id: str
    job_id: int
    status: Literal["sent", "eligible_not_sent", "excluded", "closed"]
    fit: int
    score: int
    score_breakdown: dict[str, Any]
    matched_skills: list[dict[str, Any]]
    exclusion_reason: str | None
    region_source: str
    profile_version: int
    evaluated_at: datetime


class SentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    profile_id: str
    job_id: int
    sent_at: datetime
    run_id: int


class JobStoreFailure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    source_job_id: str
    reason: str


class UpsertJobsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stored: int
    failures: list[JobStoreFailure]


class RunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    started_at: datetime
    ended_at: datetime | None = None
    outcome: str
    source_stats: dict[str, Any]
    funnel: dict[str, Any]
    status_counts: dict[str, Any]


class Storage(Protocol):
    def upsert_jobs(self, jobs: Iterable[Job]) -> UpsertJobsResult: ...

    def get_job(self, source: str, source_job_id: str) -> Job | None: ...

    def known_source_job_ids(self, source: str) -> set[str]: ...

    def get_jobs_for_evaluation(
        self, user_id: str, profile_id: str, since: datetime, max_age_days: int
    ) -> Iterable[Job]: ...

    def upsert_evaluations(self, evaluations: Iterable[JobEvaluation]) -> None: ...

    def get_evaluation(
        self, user_id: str, profile_id: str, job_id: int
    ) -> JobEvaluation | None: ...

    def add_sent(self, record: SentRecord) -> None: ...

    def has_been_sent(self, user_id: str, profile_id: str, job_id: int) -> bool: ...

    def sent_job_ids(self, user_id: str, profile_id: str) -> set[int]: ...

    def start_run(self) -> RunRecord: ...

    def finish_run(self, run: RunRecord) -> None: ...

    def get_recent_runs(self, limit: int) -> Iterable[RunRecord]: ...

    def close(self) -> None: ...
