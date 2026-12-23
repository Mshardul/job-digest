"""Per-job dry-run report writer."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from job_digest.wingman.matcher import Outcome

JOB_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
_SAFE_JOB_ID = re.compile(JOB_ID_PATTERN)


class FieldResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    required: bool
    outcome: Outcome
    entry_id: str | None = None
    score: float
    planned_answer: str | None = None


class FillReport(BaseModel):
    """Per-job report identifying the job by ``job_id`` only (no title or company)."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(pattern=JOB_ID_PATTERN)
    fields: list[FieldResult]


def write_report(
    directory: Path,
    job_id: str,
    fields: Sequence[FieldResult],
) -> Path:
    """Write ``directory/<job_id>.yaml``, replacing any earlier report."""
    if not _SAFE_JOB_ID.match(job_id):
        raise ValueError(f"unsafe job_id: {job_id!r}")
    report = FillReport(job_id=job_id, fields=list(fields))
    base = directory.resolve()
    target = (base / f"{job_id}.yaml").resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"unsafe job_id: {job_id!r}")
    directory.mkdir(parents=True, exist_ok=True)
    target.write_text(
        yaml.safe_dump(report.model_dump(mode="json"), sort_keys=False),
        encoding="utf-8",
    )
    return target
