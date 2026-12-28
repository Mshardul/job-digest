from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from job_digest.cli import main
from job_digest.config.settings import Settings
from job_digest.storage.base import JobEvaluation
from job_digest.storage.schema import ensure_schema
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore
from tests.unit.processing.helpers import make_job

PROFILE = yaml.safe_dump(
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
            }
        ],
    }
)


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "job-digest" in out
    assert "validate-profile" in out
    assert "fetch" in out
    assert "preview" in out
    assert "send" in out


def test_missing_command_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    captured = capsys.readouterr()
    assert exc.value.code == 2
    assert "job-digest" in captured.out + captured.err


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        ("answer", ["answer"]),
        ("export-review", ["export-review"]),
        ("explain", ["explain", "1"]),
        ("funnel", ["funnel"]),
        ("dry-run", ["dry-run"]),
        ("preview", ["preview"]),
    ],
)
def test_commands_refuse_in_github_actions(
    capsys: pytest.CaptureFixture[str],
    command: str,
    argv: list[str],
) -> None:
    assert main(argv, env={"GITHUB_ACTIONS": "true"}) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{command} refuses to run in GitHub Actions" in captured.err


def test_explicit_env_overrides_ambient_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["funnel", "--runs", "0"], env={}) == 1
    assert "--runs must be at least 1" in capsys.readouterr().err


def test_omitted_env_reads_ambient_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["funnel"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "funnel refuses to run in GitHub Actions" in captured.err


@pytest.mark.parametrize(
    "argv", [["funnel"], ["explain", "1"], ["export-review"]], ids=lambda a: a[0]
)
def test_read_only_commands_do_not_migrate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, argv: list[str]
) -> None:
    database = tmp_path / "empty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)
    monkeypatch.chdir(Path(__file__).resolve().parents[2])

    main(argv, env={})

    with sqlite3.connect(database) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master").fetchall()
    assert tables == []


@pytest.mark.parametrize(
    "argv", [["funnel"], ["explain", "1"], ["export-review"]], ids=lambda a: a[0]
)
def test_database_errors_do_not_name_the_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://u:p@secret-host.invalid/db"
    )
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)

    assert main(argv, env={}) == 1

    captured = capsys.readouterr()
    assert "secret-host" not in captured.out + captured.err
    assert "database error" in captured.err


def test_queries_refuses_in_github_actions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["queries"], env={"GITHUB_ACTIONS": "true"})
    captured = capsys.readouterr()
    assert code == 2
    assert "queries refuses to run in GitHub Actions" in captured.err


def test_queries_counts_good_jobs_from_stored_evaluations(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'q.db'}")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)
    ensure_schema()
    store = SQLAlchemyStore(Settings.from_env())
    assert main(["queries"]) == 0
    assert "no per-query stats stored" in capsys.readouterr().out

    store.upsert_jobs([make_job(id=None, source_job_id=name) for name in ("hi", "lo")])
    ids = store.job_ids_by_source_ids("himalayas", ["hi", "lo"])
    store.upsert_evaluations(
        [
            JobEvaluation(
                user_id="me",
                profile_id="backend-lead",
                job_id=ids[name],
                status="eligible_not_sent",
                fit=fit,
                score=fit,
                score_breakdown={},
                matched_skills=[],
                exclusion_reason=None,
                region_source="structured",
                profile_version=1,
                evaluated_at=datetime.now(UTC),
            )
            for name, fit in (("hi", 45), ("lo", 44))
        ]
    )
    run = store.start_run()
    run.outcome = "ok"
    run.source_stats = {
        "himalayas": {
            "queries": {
                "Tech Lead": {"requests": 1, "ids": ["hi", "lo"], "failed": False}
            }
        }
    }
    store.finish_run(run)
    store.close()

    assert main(["queries"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1].split() == ["1", "2", "2", "1", "-", "Tech", "Lead"]


def test_dupes_refuses_in_github_actions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["dupes"], env={"GITHUB_ACTIONS": "true"}) == 2
    assert "dupes refuses to run in GitHub Actions" in capsys.readouterr().err


def test_dupes_rejects_days_below_one(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["dupes", "--days", "0"]) == 1
    assert "--days must be at least 1" in capsys.readouterr().err


def test_dupes_reports_stored_copies(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'd.db'}")
    ensure_schema()
    store = SQLAlchemyStore(Settings.from_env())
    now = datetime.now(UTC)
    store.upsert_jobs(
        [
            make_job(id=None, source=source, source_job_id=name, posted_at=posted)
            for source, name, posted in (
                ("himalayas", "a", now),
                ("wwr", "b", now),
                ("wwr", "old", now - timedelta(days=40)),
            )
        ]
    )
    store.close()
    # The list file lands in the working directory, away from the migrations.
    monkeypatch.chdir(tmp_path)

    assert main(["dupes"]) == 0
    out = capsys.readouterr().out
    assert "2 listings from 2 sources" in out
    assert "Full list: review/dupes.txt" in out
    assert "https://" not in out
    listed = (tmp_path / "review" / "dupes.txt").read_text(encoding="utf-8")
    assert "2 listings, 1 exact groups (1 cross-source), 0 near pairs" in listed
    assert main(["dupes", "--days", "60"]) == 0
    assert "3 listings" in capsys.readouterr().out
    monkeypatch.setattr(
        SQLAlchemyStore, "get_jobs_posted_since", lambda self, since: []
    )
    assert main(["dupes"]) == 0
    assert "0 listings from 0 sources" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["preview", "dry-run"])
def test_inspect_commands_stop_instead_of_migrating(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    command: str,
) -> None:
    database = tmp_path / "empty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)
    monkeypatch.chdir(Path(__file__).resolve().parents[2])

    assert main([command], env={}) == 1

    assert "schema does not match" in capsys.readouterr().err
    with sqlite3.connect(database) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master").fetchall()
    assert tables == []


def test_opening_the_store_does_not_migrate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    database = tmp_path / "empty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")

    SQLAlchemyStore(Settings.from_env()).close()

    with sqlite3.connect(database) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master").fetchall()
    assert tables == []
