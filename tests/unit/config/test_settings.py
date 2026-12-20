"""Tests for settings with environment variable overrides."""

from __future__ import annotations

import os

import pytest

from job_digest.config.settings import Settings


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ.keys()):
        if key.startswith("JOB_DIGEST_"):
            monkeypatch.delenv(key, raising=False)

    settings = Settings.from_env()

    assert settings.max_pages_per_query == 3
    assert settings.recent_days == 7
    assert settings.max_age_days == 30
    assert settings.top_n == 10
    assert settings.retention_days == 90
    assert settings.db.warmup_on_start is False
    assert settings.alerts.enabled is True

    assert "himalayas" in settings.sources
    assert "jobicy" in settings.sources
    assert "remoteok" in settings.sources
    assert "wwr" in settings.sources

    assert settings.sources["himalayas"].queries == [
        "backend engineer",
        "tech lead",
        "python",
    ]
    assert settings.sources["jobicy"].queries == [
        "industry=engineering,geo=apac",
        "industry=engineering,geo=anywhere",
    ]
    assert settings.sources["remoteok"].queries == [
        "tags=python,golang",
        "tags=backend",
    ]
    assert settings.sources["wwr"].queries == ["backend", "devops"]


def test_settings_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ.keys()):
        if key.startswith("JOB_DIGEST_"):
            monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("JOB_DIGEST_MAX_PAGES_PER_QUERY", "5")
    monkeypatch.setenv("JOB_DIGEST_RECENT_DAYS", "14")
    monkeypatch.setenv("JOB_DIGEST_MAX_AGE_DAYS", "60")
    monkeypatch.setenv("JOB_DIGEST_TOP_N", "20")
    monkeypatch.setenv("JOB_DIGEST_RETENTION_DAYS", "180")
    monkeypatch.setenv("JOB_DIGEST_DB_WARMUP_ON_START", "true")
    monkeypatch.setenv("JOB_DIGEST_ALERTS_ENABLED", "false")

    settings = Settings.from_env()

    assert settings.max_pages_per_query == 5
    assert settings.recent_days == 14
    assert settings.max_age_days == 60
    assert settings.top_n == 20
    assert settings.retention_days == 180
    assert settings.db.warmup_on_start is True
    assert settings.alerts.enabled is False


def test_settings_source_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ.keys()):
        if key.startswith("JOB_DIGEST_"):
            monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("JOB_DIGEST_HIMALAYAS_ENABLED", "false")
    monkeypatch.setenv("JOB_DIGEST_HIMALAYAS_QUERIES", "custom query 1,custom query 2")
    monkeypatch.setenv("JOB_DIGEST_JOBICY_ENABLED", "false")

    settings = Settings.from_env()

    assert settings.sources["himalayas"].enabled is False
    assert settings.sources["himalayas"].queries == ["custom query 1", "custom query 2"]
    assert settings.sources["jobicy"].enabled is False
    assert settings.sources["remoteok"].enabled is True
    assert settings.sources["wwr"].enabled is True


def test_collect_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from job_digest.config.env import collect_required_env

    required = collect_required_env(
        source_names=["himalayas", "jobicy"],
        storage_name="sqlalchemy",
        notifier_names=["smtp"],
        renderer_name="compact",
    )

    assert "JOB_DIGEST_PROFILE" in required
    assert isinstance(required, set)


def test_unknown_adapter_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from job_digest.notifiers.registry import get_notifier
    from job_digest.renderers.registry import get_renderer
    from job_digest.sources.registry import get_source
    from job_digest.storage.registry import get_storage

    with pytest.raises(ValueError, match="Unknown source adapter"):
        get_source("nonexistent")

    with pytest.raises(ValueError, match="Unknown storage adapter"):
        get_storage("nonexistent")

    with pytest.raises(ValueError, match="Unknown notifier adapter"):
        get_notifier("nonexistent")

    with pytest.raises(ValueError, match="Unknown renderer adapter"):
        get_renderer("nonexistent")


def test_missing_required_env_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from job_digest.config.env import (
        MissingRequiredEnvVarsError,
        ensure_required_env_vars,
    )

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("NOTIFY_TO", raising=False)

    with pytest.raises(MissingRequiredEnvVarsError) as exc_info:
        ensure_required_env_vars(["DATABASE_URL", "NOTIFY_TO"])

    assert "DATABASE_URL" in str(exc_info.value)
    assert "NOTIFY_TO" in str(exc_info.value)
