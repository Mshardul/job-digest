"""Load local .env and profile.yaml for developer runs."""

from __future__ import annotations

import os
from pathlib import Path


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_local_config(directory: Path | None = None) -> None:
    if os.getenv("GITHUB_ACTIONS") == "true":
        return
    root = directory or Path.cwd()
    env_path = root / ".env"
    if env_path.is_file():
        for key, value in parse_env_file(env_path).items():
            # A value already set in the shell wins, so one run can override.
            if not os.environ.get(key):
                os.environ[key] = value
    profile_path = root / "profile.yaml"
    if profile_path.is_file():
        os.environ["JOB_DIGEST_PROFILE"] = profile_path.read_text(encoding="utf-8")
