"""Renderer protocol for Job Digest."""

from __future__ import annotations

from typing import Protocol

from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation


class Renderer(Protocol):
    def render(
        self,
        jobs: list[tuple[Job, JobEvaluation]],
        thin_day: bool,
        source_failures: list[str],
    ) -> tuple[str, str]: ...
