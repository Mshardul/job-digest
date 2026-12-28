"""Database connection management for Job Digest."""

from __future__ import annotations

import time
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session, sessionmaker

from job_digest.config.settings import Settings


def _enforce_foreign_keys(connection: DBAPIConnection, _record: object) -> None:
    # SQLite ignores foreign keys unless each connection asks for them.
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_engine_with_retry(
    database_url: str, max_retries: int = 3, base_delay: float = 0.5
) -> Engine:
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            engine = create_engine(database_url, pool_pre_ping=True)
            if engine.dialect.name == "sqlite":
                event.listen(engine, "connect", _enforce_foreign_keys)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2**attempt))
    raise RuntimeError(
        f"Failed to connect to database after {max_retries} attempts"
    ) from last_error


def maybe_warmup(
    engine: Engine, settings: Settings, max_retries: int = 3, base_delay: float = 0.5
) -> None:
    if not settings.db.warmup_on_start:
        return
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2**attempt))
    raise RuntimeError(
        f"Database warm-up failed after {max_retries} attempts"
    ) from last_error


@contextmanager
def session_scope(engine: Engine) -> Generator[Session, None, None]:
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
