from __future__ import annotations

from job_digest.processing.fingerprint import job_fingerprint
from tests.unit.processing.helpers import make_job


def test_fingerprint_changes_when_title_changes() -> None:
    first = make_job()
    second = make_job(title="Staff Engineer", title_normalized="staff engineer")
    assert job_fingerprint(first) != job_fingerprint(second)


def test_fingerprint_ignores_last_seen() -> None:
    first = make_job()
    second = make_job(last_seen_at=first.last_seen_at.replace(day=21))
    assert job_fingerprint(first) == job_fingerprint(second)
