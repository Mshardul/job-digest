from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

TEST_DB_VAR = "JOB_DIGEST_TEST_POSTGRES_URL"


@pytest.fixture(scope="module")
def test_db_url() -> Iterator[str]:
    previous = os.environ.get(TEST_DB_VAR)
    os.environ[TEST_DB_VAR] = "postgresql+psycopg://u:p@localhost/jobdigest_test"
    yield os.environ[TEST_DB_VAR]
    if previous is None:
        del os.environ[TEST_DB_VAR]
    else:
        os.environ[TEST_DB_VAR] = previous


def test_test_database_url_survives_env_cleanup(test_db_url: str) -> None:
    assert os.environ.get(TEST_DB_VAR) == test_db_url
