"""Renderer protocol for Job Digest."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from job_digest.models.job import Job
from job_digest.renderers.message import RenderedEmail
from job_digest.storage.base import JobEvaluation


class Renderer(Protocol):
    def render(
        self,
        profile_name: str,
        jobs: list[tuple[Job, JobEvaluation]],
        thin_day: bool,
        source_failures: list[str],
        timezone: str,
        now: datetime,
    ) -> RenderedEmail: ...
