"""Environment variable checks for Job Digest."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from job_digest.notifiers.registry import get_all_required_env as get_notifier_env
from job_digest.renderers.registry import get_all_required_env as get_renderer_env
from job_digest.sources.registry import get_all_required_env as get_source_env
from job_digest.storage.registry import get_all_required_env as get_storage_env


class MissingRequiredEnvVarsError(RuntimeError):
    """Raised when required environment variables are missing."""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        names = ", ".join(missing)
        super().__init__(f"Missing required environment variable(s): {names}")


def find_missing_env_vars(required: Iterable[str]) -> list[str]:
    missing: list[str] = []
    for name in required:
        if name == "JOB_DIGEST_PROFILE" and Path("profile.yaml").is_file():
            continue
        value = os.getenv(name)
        if value is None or value == "":
            missing.append(name)
    return missing


def ensure_required_env_vars(required: Iterable[str]) -> None:
    missing = find_missing_env_vars(required)
    if missing:
        raise MissingRequiredEnvVarsError(missing)


def collect_required_env(
    source_names: Iterable[str],
    storage_name: str,
    notifier_names: Iterable[str],
    renderer_name: str,
) -> set[str]:
    required: set[str] = set()
    required.update(get_source_env(source_names))
    required.update(get_storage_env([storage_name]))
    required.update(get_notifier_env(notifier_names))
    required.update(get_renderer_env([renderer_name]))
    required.add("JOB_DIGEST_PROFILE")
    return required
