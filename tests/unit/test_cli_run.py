from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from job_digest.cli import _build_sources, main
from job_digest.config.settings import Settings
from job_digest.storage.schema import ensure_schema
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore


def _minimal_profile() -> str:
    return yaml.safe_dump(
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


def test_dry_run_refuses_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = main(["dry-run"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_preview_refuses_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = main(["preview"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_run_stops_naming_missing_env_vars(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in [
        "DATABASE_URL",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "NOTIFY_TO",
        "JOB_DIGEST_PROFILE",
    ]:
        monkeypatch.delenv(name, raising=False)
    code = main(["run"])
    captured = capsys.readouterr()
    assert code == 1
    assert "DATABASE_URL" in captured.err or "Missing required" in captured.err


def test_migrate_failure_hides_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:secret@host/db")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _minimal_profile())
    monkeypatch.setattr(
        "job_digest.cli.ensure_schema",
        lambda: (_ for _ in ()).throw(
            RuntimeError("could not connect postgresql+psycopg://user:secret@host/db")
        ),
    )
    code = main(["fetch"])
    captured = capsys.readouterr()
    assert code == 1
    assert "secret" not in captured.out + captured.err
    assert "postgresql+psycopg://user:secret@host/db" not in captured.out + captured.err


def test_unknown_profile_id_fails_locally(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused.db")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _minimal_profile())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    code = main(["preview", "--profile", "does-not-exist"])
    captured = capsys.readouterr()
    assert code == 1
    assert "does-not-exist" in captured.err


def test_unknown_profile_id_hides_id_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused.db")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _minimal_profile())
    code = main(["fetch", "--profile", "does-not-exist"])
    captured = capsys.readouterr()
    assert code == 1
    assert "does-not-exist" not in captured.out + captured.err


def test_source_setup_failure_hides_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused.db")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _minimal_profile())
    monkeypatch.setattr(
        "job_digest.cli._build_sources",
        lambda settings, store: (_ for _ in ()).throw(
            RuntimeError("could not connect postgresql+psycopg://user:secret@host/db")
        ),
    )
    code = main(["fetch"])
    captured = capsys.readouterr()
    assert code == 1
    assert "secret" not in captured.out + captured.err
    assert "postgresql+psycopg://user:secret@host/db" not in captured.out + captured.err


def test_build_sources_includes_wwr_unless_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'build.db'}")
    ensure_schema()
    store = SQLAlchemyStore(Settings.from_env())
    names = [s.name for s in _build_sources(Settings.from_env(), store)]
    assert names == ["himalayas", "wwr"]
    monkeypatch.setenv("JOB_DIGEST_WWR_ENABLED", "false")
    names = [s.name for s in _build_sources(Settings.from_env(), store)]
    assert names == ["himalayas"]
    store.close()
