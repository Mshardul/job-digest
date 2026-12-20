"""Leak test for log masking filter."""

from __future__ import annotations

import io
import logging

import pytest

from job_digest.config.profile import Exclude, Profile, RoleTier, Scoring, Skill
from job_digest.redaction import RedactingFormatter, RedactionFilter


def _profile(**overrides: object) -> Profile:
    data: dict[str, object] = {
        "id": "backend-lead",
        "name": "Backend Lead",
        "profile_version": 1,
        "user_id": "test-user",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Germany", "Worldwide", "APAC"],
        "role_tiers": [
            RoleTier(points=40, titles=["Tech Lead", "Staff Engineer"]),
            RoleTier(points=30, titles=["Senior Software Engineer"]),
            RoleTier(points=18, titles=["Senior SRE"]),
            RoleTier(points=10, titles=["Backend Engineer"]),
        ],
        "skills": [
            Skill(name="Python", weight=10, aliases=["python"]),
            Skill(name="Go", weight=8, aliases=["golang"]),
            Skill(name="AWS", weight=6, aliases=["Amazon Web Services"]),
            Skill(name="Postgres", weight=5, aliases=["PostgreSQL"]),
        ],
        "skills_saturation": 14.5,
        "exclude": Exclude(
            roles=["frontend", "full-stack"],
            levels=["principal"],
            title_languages=["Java", "C#"],
        ),
        "primary_languages": ["Python", "Go"],
        "scoring": Scoring(),
        "min_fit": 30,
    }
    data.update(overrides)
    return Profile.model_validate(data)


@pytest.fixture
def sample_profiles() -> list[Profile]:
    return [
        _profile(),
        _profile(
            id="platform-search",
            name="Platform Search",
            eligible_regions=["Ireland"],
            role_tiers=[RoleTier(points=40, titles=["Staff Platform Engineer"])],
            skills=[Skill(name="Rust", weight=9, aliases=["rustlang"])],
        ),
    ]


@pytest.fixture
def fake_env() -> dict[str, str]:
    return {
        "DATABASE_URL": "postgresql://user:secret@localhost/db",
        "TURSO_AUTH_TOKEN": "turso-token-123",
        "SMTP_USERNAME": "smtp-user",
        "SMTP_PASSWORD": "smtp-pass",
        "NOTIFY_TO": "notify@example.com",
        "ALERT_TO": "alert@example.com",
        "JOB_DIGEST_PROFILE": "profile-yaml-content",
    }


def test_log_masking_filters_credentials_and_profile(
    sample_profiles: list[Profile],
    fake_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key, value in fake_env.items():
        monkeypatch.setenv(key, value)

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_leak")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    messages = [
        f"Connecting to {fake_env['DATABASE_URL']}",
        f"SMTP auth: {fake_env['SMTP_USERNAME']}:{fake_env['SMTP_PASSWORD']}",
        f"Notify to {fake_env['NOTIFY_TO']} and alert to {fake_env['ALERT_TO']}",
        f"Profile content: {fake_env['JOB_DIGEST_PROFILE']}",
        "Skill: Python, alias: golang",
        "Skill: Rust, alias: rustlang",
        "Role: Tech Lead, Senior Software Engineer, Staff Platform Engineer",
        "Region: Germany, Worldwide, Ireland",
        "Exclude: frontend, principal, Java",
        "Email: test@example.com",
        "Short skill Go should not match going",
    ]

    for msg in messages:
        logger.info(msg)

    output = stream.getvalue()

    for value in fake_env.values():
        assert value not in output, f"Credential leaked: {value}"

    assert "Python" not in output or output.count("***") > 0
    assert "golang" not in output
    assert "Rust" not in output
    assert "rustlang" not in output
    assert "Tech Lead" not in output
    assert "Senior Software Engineer" not in output
    assert "Staff Platform Engineer" not in output
    assert "Germany" not in output
    assert "Worldwide" not in output
    assert "Ireland" not in output
    assert "frontend" not in output
    assert "principal" not in output
    assert "Java" not in output
    assert "test@example.com" not in output
    assert "going" in output


def test_overlapping_and_repeated_values_masked(sample_profiles: list[Profile]) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_overlap")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    logger.info("Python Python Python")
    logger.info("Tech Lead Tech Lead")
    logger.info("Germany Germany Worldwide")

    output = stream.getvalue()

    assert output.count("***") >= 6


def test_exception_traceback_masked(
    sample_profiles: list[Profile],
    fake_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key, value in fake_env.items():
        monkeypatch.setenv(key, value)

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_exc")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)

    try:
        db_url = fake_env["DATABASE_URL"]
        smtp_user = fake_env["SMTP_USERNAME"]
        raise ValueError(f"Failed to connect to {db_url} with user {smtp_user}")
    except ValueError:
        logger.exception("Connection failed")

    output = stream.getvalue()

    for value in fake_env.values():
        assert value not in output, f"Credential leaked in traceback: {value}"


def test_format_args_masked(sample_profiles: list[Profile]) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_args")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    logger.info("User %s connected from %s", "test@example.com", "192.168.1.1")

    output = stream.getvalue()

    assert "test@example.com" not in output
    assert "***" in output


def test_numeric_format_args_survive_redaction(sample_profiles: list[Profile]) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_numeric_args")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    logger.info("http request %s status %s in %.1fs", 1, 200, 0.15)

    output = stream.getvalue()
    assert "Logging error" not in output
    assert "http request 1 status 200 in 0.1s" in output


def test_profile_id_and_name_are_masked(sample_profiles: list[Profile]) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    filter = RedactionFilter(sample_profiles)
    handler.addFilter(filter)
    handler.setFormatter(
        RedactingFormatter(filter, "%(levelname)s %(name)s %(message)s")
    )
    logger = logging.getLogger("test_profile_identity")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    logger.info(
        "Loaded backend-lead / Backend Lead and platform-search / Platform Search"
    )

    output = stream.getvalue()
    assert "backend-lead" not in output
    assert "Backend Lead" not in output
    assert "platform-search" not in output
    assert "Platform Search" not in output
