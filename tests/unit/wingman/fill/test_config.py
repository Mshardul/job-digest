from __future__ import annotations

from pathlib import Path

import pytest

from job_digest.wingman.fill.config import ConfigError, database_url, load_config


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "wingman.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_file(tmp_path: Path) -> None:
    config = load_config(_write(tmp_path, "profile: backend\nhumanizer: careful\n"))
    assert config.profile == "backend"
    assert config.humanizer == "careful"


def test_humanizer_defaults_to_normal(tmp_path: Path) -> None:
    assert load_config(_write(tmp_path, "profile: backend\n")).humanizer == "normal"


def test_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "wingman.yaml")


def test_missing_profile_names_the_key(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="profile"):
        load_config(_write(tmp_path, "humanizer: fast\n"))


def test_empty_file_names_the_key(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="profile"):
        load_config(_write(tmp_path, ""))


def test_bad_humanizer_names_the_key_not_the_value(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="humanizer") as info:
        load_config(_write(tmp_path, "profile: backend\nhumanizer: turbo-secret\n"))
    assert "turbo-secret" not in str(info.value)


def test_unknown_key_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="daily_cap"):
        load_config(_write(tmp_path, "profile: backend\ndaily_cap: 10\n"))


def test_database_url_reads_its_own_variable() -> None:
    env = {"WINGMAN_DATABASE_URL": "sqlite:///a.db", "DATABASE_URL": "sqlite:///b.db"}
    assert database_url(env) == "sqlite:///a.db"


def test_database_url_has_no_fallback_and_names_the_variable() -> None:
    with pytest.raises(ConfigError, match="WINGMAN_DATABASE_URL") as info:
        database_url({"DATABASE_URL": "sqlite:///b.db"})
    assert "b.db" not in str(info.value)
