from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime, timedelta

import pytest
import yaml

from job_digest.config.profile import load_profiles
from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.pipeline import run_pipeline
from job_digest.redaction import setup_logging
from job_digest.renderers.compact import CompactRenderer
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from tests.unit.test_pipeline import FakeNotifier, FakeSource

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)


def test_logs_contain_no_job_or_profile_content(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{handle.name}")
    monkeypatch.setenv(
        "JOB_DIGEST_PROFILE",
        yaml.safe_dump(
            {
                "user_id": "me",
                "timezone": "Europe/Berlin",
                "eligible_regions": ["Worldwide"],
                "min_fit": 45,
                "profiles": [
                    {
                        "id": "backend-lead",
                        "name": "Backend Lead",
                        "profile_version": 1,
                        "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                        "skills": [{"name": "Python", "weight": 10}],
                        "skills_saturation": 10,
                    }
                ],
            }
        ),
    )
    profiles = load_profiles()
    setup_logging(profiles)

    store = SQLAlchemyStore(Settings.from_env(), migrate=True)
    job = Job(
        source="himalayas",
        source_job_id="secret-job",
        source_url="https://example.test/jobs/secret-job",
        apply_url="https://example.test/apply/secret-job",
        title="Tech Lead",
        title_normalized="tech lead",
        company="Northwind Labs",
        company_normalized="northwind labs",
        regions=["Worldwide"],
        posted_at=NOW - timedelta(days=1),
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="Python",
        tags=["Python"],
    )
    run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [FakeSource([job])],
        CompactRenderer(),
        FakeNotifier(),
        NOW,
        "digest@example.test",
    )
    store.close()
    os.unlink(handle.name)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    for secret in [
        "Tech Lead",
        "Northwind Labs",
        "Python",
        "Backend Lead",
        "backend-lead",
        "digest@example.test",
    ]:
        assert secret not in output
    assert "candidates" in output
    assert "writing" in output
    assert "evaluations" in output
