"""Log masking filter for Job Digest."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from job_digest.config.profile import Profile

CREDENTIAL_ENV_VARS = (
    "DATABASE_URL",
    "TURSO_AUTH_TOKEN",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "NOTIFY_TO",
    "ALERT_TO",
    "JOB_DIGEST_PROFILE",
)

EMAIL_PATTERN: re.Pattern[str] = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"
)


def _build_profile_patterns(profiles: Sequence[Profile]) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    words: set[str] = set()

    for profile in profiles:
        words.add(profile.id)
        words.add(profile.name)
        for skill in profile.skills:
            words.add(skill.name)
            words.update(skill.aliases)

        for tier in profile.role_tiers:
            words.update(tier.titles)

        words.update(profile.eligible_regions)

        words.update(profile.exclude.roles)
        words.update(profile.exclude.levels)
        words.update(profile.exclude.title_languages)

    for word in sorted(words, key=len, reverse=True):
        if not word:
            continue
        escaped = re.escape(word)
        pattern = re.compile(rf"\b{escaped}\b", re.IGNORECASE)
        patterns.append(pattern)

    return patterns


def _build_env_patterns() -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    for var in CREDENTIAL_ENV_VARS:
        value = os.getenv(var)
        if value:
            escaped = re.escape(value)
            patterns.append(re.compile(escaped))
    return patterns


class RedactionFilter(logging.Filter):
    def __init__(self, profiles: Sequence[Profile] | None = None) -> None:
        super().__init__()
        self._profiles = profiles
        self._env_patterns = _build_env_patterns()
        self._profile_patterns = _build_profile_patterns(profiles) if profiles else []
        self._email_pattern = EMAIL_PATTERN

    def _mask(self, text: str) -> str:
        for pattern in self._env_patterns:
            text = pattern.sub("***", text)
        for pattern in self._profile_patterns:
            text = pattern.sub("***", text)
        text = self._email_pattern.sub("***", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            record.args = tuple(self._mask(str(arg)) for arg in record.args)
        record.msg = self._mask(str(record.msg))
        return True


class RedactingFormatter(logging.Formatter):
    def __init__(self, filter: RedactionFilter, fmt: str | None = None) -> None:
        super().__init__(fmt)
        self._filter = filter

    def format(self, record: logging.LogRecord) -> str:
        if record.exc_info and not record.exc_text:
            record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = self._filter._mask(record.exc_text)
        return super().format(record)


def setup_logging(
    profiles: Sequence[Profile] | None = None, level: int = logging.INFO
) -> None:
    filter = RedactionFilter(profiles)
    handler = logging.StreamHandler()
    handler.addFilter(filter)
    formatter = RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
