from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from job_digest.cli import main
from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.storage.base import SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore

PROFILES = yaml.safe_dump(
    {
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Worldwide"],
        "min_fit": 45,
        "profiles": [
            {
                "id": profile_id,
                "name": profile_id.upper(),
                "profile_version": 1,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
            }
            for profile_id in ("a", "b")
        ],
    }
)


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = f"sqlite:///{tmp_path / 'tracker.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILES)
    return url


def seed_verdict(profile_id: str) -> None:
    """One sent job, marked good for one profile."""
    store = SQLAlchemyStore(Settings.from_env(), migrate=True)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    store.upsert_jobs(
        [
            Job(
                source="himalayas",
                source_job_id="1",
                source_url="https://example.test/1",
                apply_url="https://example.test/1",
                title="Tech Lead",
                title_normalized="tech lead",
                company="Acme",
                company_normalized="acme",
                posted_at=now,
                first_seen_at=now,
                last_seen_at=now,
            )
        ]
    )
    job = store.get_job("himalayas", "1")
    assert job is not None and job.id is not None
    store.add_sent(
        SentRecord(
            user_id="me", profile_id=profile_id, job_id=job.id, sent_at=now, run_id=1
        )
    )
    store.set_verdict("me", profile_id, job.id, "good", now)
    store.close()


def test_feedback_refuses_in_github_actions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["feedback"], env={"GITHUB_ACTIONS": "true"}) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "feedback refuses to run in GitHub Actions" in captured.err


def test_feedback_unknown_profile(
    database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["feedback", "--profile", "zzz"]) == 1
    assert "unknown profile: zzz" in capsys.readouterr().err


def test_feedback_reports_each_profile_on_its_own(
    database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_verdict("a")
    capsys.readouterr()

    assert main(["feedback"]) == 0
    out = capsys.readouterr().out
    assert "a: good 1  bad 0" in out
    assert "b: no verdicts yet" in out

    assert main(["feedback", "--profile", "b"]) == 0
    assert capsys.readouterr().out == "b: no verdicts yet\n"


def test_feedback_does_not_migrate(
    database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["feedback"]) == 1
    captured = capsys.readouterr()
    assert "feedback: database error" in captured.err
    assert "job_" not in captured.err


def test_tracker_refuses_in_github_actions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["tracker"], env={"GITHUB_ACTIONS": "true"}) == 2
    assert "tracker refuses to run in GitHub Actions" in capsys.readouterr().err


def test_tracker_names_a_missing_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILES)

    assert main(["tracker"]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err


def test_tracker_missing_profile_file(
    database: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("JOB_DIGEST_PROFILE")
    monkeypatch.chdir(tmp_path)

    assert main(["tracker"]) == 1
    assert capsys.readouterr().err


def test_tracker_busy_port_names_the_flag(
    database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        code = main(["tracker", "--port", str(taken.getsockname()[1])])

    assert code == 1
    assert "--port" in capsys.readouterr().err
