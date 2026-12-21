from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_digest.cli import main
from job_digest.config.profile import Profile
from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.review import build_rows, write_csv
from job_digest.storage.base import JobEvaluation, SentRecord
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def _profile() -> Profile:
    return Profile.model_validate(
        {
            "id": "backend-lead",
            "name": "Backend Lead",
            "user_id": "me",
            "timezone": "Europe/Berlin",
            "eligible_regions": ["Worldwide"],
            "min_fit": 45,
            "profile_version": 1,
            "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
            "skills": [{"name": "Python", "weight": 10}],
        }
    )


def _add(
    store: SQLAlchemyStore,
    slug: str,
    status: str,
    fit: int,
    reason: str | None = None,
    title: str = "Tech Lead",
) -> int:
    store.upsert_jobs(
        [
            Job(
                source="himalayas",
                source_job_id=slug,
                source_url=f"https://example.test/{slug}",
                apply_url=f"https://example.test/{slug}",
                title=title,
                title_normalized="tech lead",
                company="Example Co",
                company_normalized="example co",
                posted_at=NOW - timedelta(days=1),
                first_seen_at=NOW,
                last_seen_at=NOW,
            )
        ]
    )
    job = store.get_job("himalayas", slug)
    assert job is not None and job.id is not None
    store.upsert_evaluations(
        [
            JobEvaluation(
                user_id="me",
                profile_id="backend-lead",
                job_id=job.id,
                status=status,  # type: ignore[arg-type]
                fit=fit,
                score=fit,
                score_breakdown={},
                matched_skills=[{"name": "Python"}],
                exclusion_reason=reason,
                region_source="none",
                profile_version=1,
                evaluated_at=NOW,
            )
        ]
    )
    return job.id


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SQLAlchemyStore:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'review.db'}")
    database = SQLAlchemyStore(Settings.from_env())
    yield database
    database.close()


def test_rows_cover_sent_unsent_and_excluded(store: SQLAlchemyStore) -> None:
    sent_id = _add(store, "sent", "sent", 80)
    store.add_sent(
        SentRecord(
            user_id="me",
            profile_id="backend-lead",
            job_id=sent_id,
            sent_at=NOW,
            run_id=1,
        )
    )
    _add(store, "low", "eligible_not_sent", 10)
    _add(store, "high", "eligible_not_sent", 70)
    _add(store, "no", "excluded", 0, "region", title="=HYPERLINK(1)")

    rows = build_rows(store, _profile(), NOW - timedelta(days=30))

    assert [(r["group"], r["fit"], r["reason"]) for r in rows] == [
        ("sent", "80", ""),
        ("not_sent", "70", ""),
        ("not_sent", "10", "below min_fit"),
        ("excluded", "0", "region"),
    ]
    assert rows[-1]["title"] == "'=HYPERLINK(1)"
    assert rows[0]["skills"] == "Python"


def test_rewriting_keeps_typed_verdicts(tmp_path: Path) -> None:
    path = tmp_path / "review" / "backend-lead.csv"
    row = {"verdict": "", "url": "https://example.test/a", "title": "Tech Lead"}
    write_csv(path, [row])
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(
        text.replace("\n,,,,,Tech Lead", "\ngood,,,,,Tech Lead"),
        encoding="utf-8-sig",
    )
    write_csv(path, [row])
    with path.open(encoding="utf-8-sig", newline="") as handle:
        assert [r["verdict"] for r in csv.DictReader(handle)] == ["good"]


def test_export_review_refuses_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["export-review"]) == 2
    assert capsys.readouterr().out == ""
