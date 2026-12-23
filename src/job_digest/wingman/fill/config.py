"""Wingman fill settings (`private/wingman.yaml`) and the database key."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

DATABASE_URL_VAR = "WINGMAN_DATABASE_URL"


class ConfigError(ValueError):
    """The Wingman settings or database key are missing or invalid."""


class WingmanConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: str
    humanizer: Literal["careful", "normal", "fast"] = "normal"


def load_config(path: Path) -> WingmanConfig:
    """Load the settings; errors name the key and never echo a value."""
    if not path.exists():
        raise ConfigError(f"{path}: file not found")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"{path}: cannot read ({type(exc).__name__})") from None
    try:
        return WingmanConfig.model_validate({} if raw is None else raw)
    except ValidationError as exc:
        problems = []
        for error in exc.errors(include_input=False, include_url=False):
            key = ".".join(str(part) for part in error["loc"]) or "config"
            problems.append(f"{key}: {error['msg']}")
        raise ConfigError(f"{path}: " + "; ".join(problems)) from None


def database_url(env: Mapping[str, str] | None = None) -> str:
    """Return the fill database URL; there is no fallback to DATABASE_URL."""
    value = (os.environ if env is None else env).get(DATABASE_URL_VAR)
    if not value:
        raise ConfigError(f"{DATABASE_URL_VAR} is not set; set it in your .env")
    return value
