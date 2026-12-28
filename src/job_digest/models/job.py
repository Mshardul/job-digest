"""Normalized job model for Job Digest."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    # The listing this one is a copy of. Set by marking, never by a source.
    duplicate_of: int | None = None
    source: Literal["himalayas", "jobicy", "remoteok", "wwr"]
    source_job_id: str
    source_url: str
    apply_url: str
    title: str
    title_normalized: str
    company: str
    company_normalized: str
    employment_type: str | None = None
    seniority: str | None = None
    regions: list[str] = Field(default_factory=list)
    timezone_restriction: str | None = None
    pay_min: int | None = None
    pay_max: int | None = None
    currency: str | None = None
    pay_period: Literal["hour", "month", "year"] | None = None
    pay_raw: str | None = None
    posted_at: datetime
    first_seen_at: datetime
    last_seen_at: datetime
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    also_on: list[str] = Field(default_factory=list)

    @field_validator("posted_at", "first_seen_at", "last_seen_at", mode="before")
    @classmethod
    def ensure_utc(cls, value: datetime | str) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
