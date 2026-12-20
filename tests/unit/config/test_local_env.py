from __future__ import annotations

import os
from pathlib import Path

import pytest

from job_digest.config.local_env import load_local_config, parse_env_file


def test_parse_env_file_accepts_export_prefix(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("export DATABASE_URL=sqlite:///local.db\n", encoding="utf-8")
    values = parse_env_file(path)
    assert values["DATABASE_URL"] == "sqlite:///local.db"


def test_parse_env_file_keeps_ampersand_in_quoted_url(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text(
        'DATABASE_URL="postgresql+psycopg://user:pass@host/db?sslmode=require&channel_binding=require"\n',
        encoding="utf-8",
    )
    values = parse_env_file(path)
    assert (
        values["DATABASE_URL"]
        == "postgresql+psycopg://user:pass@host/db?sslmode=require&channel_binding=require"
    )


def test_load_local_config_reads_dotenv_and_profile_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JOB_DIGEST_PROFILE", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    (tmp_path / ".env").write_text(
        "DATABASE_URL=sqlite:///local.db\n", encoding="utf-8"
    )
    (tmp_path / "profile.yaml").write_text("user_id: from-file\n", encoding="utf-8")

    load_local_config(tmp_path)

    assert os.environ["DATABASE_URL"] == "sqlite:///local.db"
    assert os.environ["JOB_DIGEST_PROFILE"] == "user_id: from-file\n"


def test_dotenv_overrides_stale_shell_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///stale.db")
    (tmp_path / ".env").write_text(
        "DATABASE_URL=sqlite:///local.db\n", encoding="utf-8"
    )

    load_local_config(tmp_path)

    assert os.environ["DATABASE_URL"] == "sqlite:///local.db"


def test_profile_file_overrides_stale_env_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("JOB_DIGEST_PROFILE", "user_id: from-env\n")
    (tmp_path / "profile.yaml").write_text("user_id: from-file\n", encoding="utf-8")

    load_local_config(tmp_path)

    assert os.environ["JOB_DIGEST_PROFILE"] == "user_id: from-file\n"


def test_load_local_config_skips_in_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("DATABASE_URL", "from-actions")
    (tmp_path / ".env").write_text("DATABASE_URL=from-file\n", encoding="utf-8")

    load_local_config(tmp_path)

    assert os.environ["DATABASE_URL"] == "from-actions"
