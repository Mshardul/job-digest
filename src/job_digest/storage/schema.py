"""Schema migration management for Job Digest."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from job_digest.storage.connection import create_engine_with_retry

logger = logging.getLogger(__name__)


def alembic_ini_path() -> Path:
    cwd_ini = Path.cwd() / "alembic.ini"
    if cwd_ini.is_file():
        return cwd_ini
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "alembic.ini"
        if candidate.is_file() and (parent / "migrations").is_dir():
            return candidate
    raise RuntimeError("alembic.ini not found")


def ensure_schema(database_url: str | None = None) -> None:
    if database_url is None:
        database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL not set")

    engine = create_engine_with_retry(database_url)
    try:
        alembic_cfg = Config(str(alembic_ini_path()))
        alembic_cfg.set_main_option("sqlalchemy.url", database_url)
        alembic_cfg.attributes["database_url"] = database_url
        logger.info("applying migrations")
        command.upgrade(alembic_cfg, "head")
        logger.info("migrations applied")
    except Exception as e:
        raise RuntimeError(f"Schema migration failed: {e}") from e
    finally:
        engine.dispose()


def schema_is_current(database_url: str | None = None) -> bool:
    """Compare the database revision with the code's, changing nothing."""
    if database_url is None:
        database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL not set")

    script = ScriptDirectory.from_config(Config(str(alembic_ini_path())))
    engine = create_engine_with_retry(database_url)
    try:
        with engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_heads()
    finally:
        engine.dispose()
    return set(current) == set(script.get_heads())
