from __future__ import annotations

import os

import pytest

from job_digest.redaction import CREDENTIAL_ENV_VARS

AMBIENT_ENV_VARS = (
    *CREDENTIAL_ENV_VARS,
    "GITHUB_ACTIONS",
    "SMTP_HOST",
    "SMTP_PORT",
)


@pytest.fixture(autouse=True)
def hermetic_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in AMBIENT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        # Names the throwaway test database; the Postgres tests read it.
        if name.startswith("JOB_DIGEST_") and name != "JOB_DIGEST_TEST_POSTGRES_URL":
            monkeypatch.delenv(name, raising=False)
