"""Refuse to run destructive database tests against a real database."""

from __future__ import annotations

from sqlalchemy.engine import make_url


def require_test_database(database_url: str) -> None:
    """The Postgres tests drop every table, so the name must end in _test."""
    if not (make_url(database_url).database or "").endswith("_test"):
        # The URL holds a password, so it is left out of the message.
        raise RuntimeError(
            "JOB_DIGEST_TEST_POSTGRES_URL must name a database ending in _test"
        )
