"""Storage protocol for Job Digest."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from job_digest.models.job import Job


@dataclass(frozen=True)
class DuplicateRow:
    """The fields that decide whether a listing is a copy."""

    id: int
    company_normalized: str
    title: str
    posted_at: datetime
    first_seen_at: datetime
    duplicate_of: int | None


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


TrackStatus = Literal[
    "new",
    "saved",
    "applied",
    "interviewing",
    "offer",
    "accepted",
    "skipped",
    "rejected",
    "withdrawn",
]
Verdict = Literal["good", "bad"]


class SentRow(BaseModel):
    """One job sent to one profile, with what the owner recorded about it."""

    model_config = ConfigDict(extra="forbid")

    user_id: str
    profile_id: str
    job_id: int
    sent_at: datetime
    title: str
    company: str
    apply_url: str
    score: int | None
    matched_tier: int | None
    skills: list[str]
    verdict: Verdict | None
    status: TrackStatus
    note: str
    applied_at: datetime | None
    # The latest stored score detail; all None when no score is stored.
    breakdown: dict[str, Any] | None = None
    profile_version: int | None = None
    evaluated_at: datetime | None = None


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

    def find_job(self, ref: str) -> Job | None:
        """A stored job by numeric id, or by exact source or apply URL."""
        ...

    def known_source_job_ids(self, source: str) -> set[str]: ...

    def get_jobs_for_evaluation(
        self, user_id: str, profile_id: str, since: datetime
    ) -> Iterable[Job]: ...

    def get_jobs_posted_since(self, since: datetime) -> list[Job]:
        """Stored jobs of every source, whatever profile found them."""
        ...

    def duplicate_rows(self) -> list[DuplicateRow]: ...

    def set_duplicate_of(self, changes: Mapping[int, int | None]) -> None: ...

    def sent_group_ids(self, user_id: str, profile_id: str) -> set[int]:
        """The original's id, or its own, for every job sent to the profile."""
        ...

    def sent_titles_since(
        self, user_id: str, profile_id: str, since: datetime
    ) -> set[tuple[str, str]]:
        """Company key and title of each job sent to the profile since then."""
        ...

    def job_ids_by_source_ids(
        self, source: str, source_job_ids: Iterable[str]
    ) -> dict[str, int]: ...

    def link_profile_jobs(
        self,
        user_id: str,
        profile_id: str,
        job_ids: Iterable[int],
        seen_at: datetime,
    ) -> None: ...

    def profile_job_match(
        self, user_id: str, profile_id: str, job_id: int
    ) -> tuple[int | None, str | None]: ...

    def profile_job_matches(
        self, user_id: str, profile_id: str, job_ids: Iterable[int]
    ) -> dict[int, tuple[int | None, str | None]]: ...

    def mark_profile_job_evaluated(
        self,
        user_id: str,
        profile_id: str,
        job_id: int,
        profile_version: int,
        fingerprint: str,
        evaluated_at: datetime,
    ) -> None: ...

    def mark_profile_jobs_evaluated(
        self,
        user_id: str,
        profile_id: str,
        rows: Iterable[tuple[int, int, str, datetime]],
    ) -> None: ...

    def upsert_evaluations(self, evaluations: Iterable[JobEvaluation]) -> None: ...

    def get_evaluation(
        self, user_id: str, profile_id: str, job_id: int
    ) -> JobEvaluation | None: ...

    def get_evaluations(
        self, user_id: str, profile_id: str, job_ids: Iterable[int]
    ) -> dict[int, JobEvaluation]: ...

    def add_sent(self, record: SentRecord) -> None: ...

    def add_sent_many(self, records: Iterable[SentRecord]) -> None: ...

    def has_been_sent(self, user_id: str, profile_id: str, job_id: int) -> bool: ...

    def sent_job_ids(self, user_id: str, profile_id: str) -> set[int]: ...

    def sent_rows(self, user_id: str, job_id: int | None = None) -> list[SentRow]:
        """Every sent job of a user, newest first."""
        ...

    def set_verdict(
        self,
        user_id: str,
        profile_id: str,
        job_id: int,
        verdict: Verdict | None,
        at: datetime,
    ) -> None: ...

    def set_verdicts(
        self,
        keys: Sequence[tuple[str, str, int]],
        verdict: Verdict | None,
        at: datetime,
    ) -> None:
        """``set_verdict`` for several rows: all are written, or none."""
        ...

    def set_statuses(
        self, jobs: Sequence[tuple[str, int]], status: TrackStatus, at: datetime
    ) -> None:
        """One status for several jobs: all are written, or none."""
        ...

    def set_tracking(
        self,
        user_id: str,
        job_id: int,
        status: TrackStatus | None,
        note: str | None,
        at: datetime,
    ) -> None:
        """Change what is given; ``None`` keeps the stored value."""
        ...

    def start_run(self) -> RunRecord: ...

    def finish_run(self, run: RunRecord) -> None: ...

    def get_recent_runs(self, limit: int) -> Iterable[RunRecord]: ...

    def close(self) -> None: ...
