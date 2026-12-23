"""Database log of Wingman fill attempts (counts and keys only, never form text)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from job_digest.storage.connection import create_engine_with_retry, session_scope
from job_digest.storage.schema import ensure_schema
from job_digest.storage.tables import FillAttemptTable

Outcome = Literal["applied", "skipped", "pause", "quit"]
VALID_OUTCOMES: frozenset[str] = frozenset(get_args(Outcome))


class FillStoreError(RuntimeError):
    """An attempt could not be written; the message never holds the database URL."""


@dataclass(frozen=True)
class FillAttempt:
    user_id: str
    profile_id: str
    job_id: int
    run_id: str
    host: str
    live: bool
    outcome: Outcome
    started_at: datetime
    ended_at: datetime
    humanizer: str | None
    seed: int | None
    fields_match: int
    fields_unsure: int
    fields_no_match: int
    blockers: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.outcome not in VALID_OUTCOMES:
            raise ValueError(f"unknown outcome: {self.outcome!r}")
        if self.live and (self.humanizer is None or self.seed is None):
            raise ValueError("a live attempt needs the humanizer profile and seed")
        if not self.live and (self.humanizer is not None or self.seed is not None):
            raise ValueError("a dry attempt types nothing, so it has no humanizer")
        if min(self.fields_match, self.fields_unsure, self.fields_no_match) < 0:
            raise ValueError("field counts cannot be negative")
        if self.ended_at < self.started_at:
            raise ValueError("end time is before start time")


class FillStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @classmethod
    def open(cls, database_url: str) -> FillStore:
        """Migrate the database at ``database_url`` and connect to it."""
        ensure_schema(database_url)
        return cls(create_engine_with_retry(database_url))

    def add(self, attempt: FillAttempt) -> None:
        row = FillAttemptTable(
            user_id=attempt.user_id,
            profile_id=attempt.profile_id,
            job_id=attempt.job_id,
            run_id=attempt.run_id,
            host=attempt.host,
            live=attempt.live,
            outcome=attempt.outcome,
            started_at=attempt.started_at,
            ended_at=attempt.ended_at,
            humanizer=attempt.humanizer,
            seed=attempt.seed,
            fields_match=attempt.fields_match,
            fields_unsure=attempt.fields_unsure,
            fields_no_match=attempt.fields_no_match,
            blockers=list(attempt.blockers),
        )
        try:
            with session_scope(self._engine) as session:
                session.add(row)
        except SQLAlchemyError as exc:
            raise FillStoreError(
                f"could not record the fill attempt ({type(exc).__name__})"
            ) from None

    def close(self) -> None:
        self._engine.dispose()
