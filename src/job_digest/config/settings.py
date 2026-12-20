"""Settings for Job Digest with environment variable overrides."""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field


class SourceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    queries: list[str] = Field(default_factory=list)


class DBSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warmup_on_start: bool = False


class AlertsSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: dict[str, SourceSettings] = Field(default_factory=dict)
    max_pages_per_query: int = 3
    recent_days: int = 7
    max_age_days: int = 30
    top_n: int = 10
    retention_days: int = 90
    db: DBSettings = Field(default_factory=DBSettings)
    alerts: AlertsSettings = Field(default_factory=AlertsSettings)

    @classmethod
    def from_env(cls) -> Settings:
        settings = cls()

        default_sources: dict[str, SourceSettings] = {
            "himalayas": SourceSettings(
                enabled=True,
                queries=["backend engineer", "tech lead", "python"],
            ),
            "jobicy": SourceSettings(
                enabled=True,
                queries=[
                    "industry=engineering,geo=apac",
                    "industry=engineering,geo=anywhere",
                ],
            ),
            "remoteok": SourceSettings(
                enabled=True,
                queries=["tags=python,golang", "tags=backend"],
            ),
            "wwr": SourceSettings(
                enabled=True,
                queries=["backend", "devops"],
            ),
        }

        for name, default in default_sources.items():
            env_prefix = f"JOB_DIGEST_{name.upper()}_"
            enabled = os.getenv(f"{env_prefix}ENABLED", "true").lower() == "true"
            queries_env = os.getenv(f"{env_prefix}QUERIES")
            queries = queries_env.split(",") if queries_env else default.queries
            settings.sources[name] = SourceSettings(enabled=enabled, queries=queries)

        settings.max_pages_per_query = int(
            os.getenv("JOB_DIGEST_MAX_PAGES_PER_QUERY", "3")
        )
        settings.recent_days = int(os.getenv("JOB_DIGEST_RECENT_DAYS", "7"))
        settings.max_age_days = int(os.getenv("JOB_DIGEST_MAX_AGE_DAYS", "30"))
        settings.top_n = int(os.getenv("JOB_DIGEST_TOP_N", "10"))
        settings.retention_days = int(os.getenv("JOB_DIGEST_RETENTION_DAYS", "90"))
        settings.db.warmup_on_start = (
            os.getenv("JOB_DIGEST_DB_WARMUP_ON_START", "false").lower() == "true"
        )
        settings.alerts.enabled = (
            os.getenv("JOB_DIGEST_ALERTS_ENABLED", "true").lower() == "true"
        )

        return settings
