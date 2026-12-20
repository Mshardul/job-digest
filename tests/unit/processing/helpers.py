from __future__ import annotations

from datetime import UTC, datetime, timedelta

from job_digest.config.profile import Exclude, Profile, RoleTier, Scoring, Skill
from job_digest.models.job import Job

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)


def make_job(**overrides: object) -> Job:
    data: dict[str, object] = {
        "id": 1,
        "source": "himalayas",
        "source_job_id": "job-1",
        "source_url": "https://example.test/jobs/1",
        "apply_url": "https://example.test/apply/1",
        "title": "Senior Backend Engineer",
        "title_normalized": "senior backend engineer",
        "company": "Northwind Labs",
        "company_normalized": "northwind labs",
        "employment_type": "Full Time",
        "seniority": "Senior",
        "regions": ["Worldwide"],
        "timezone_restriction": None,
        "pay_min": 120000,
        "pay_max": 150000,
        "currency": "USD",
        "pay_period": "year",
        "pay_raw": "120000-150000 USD year",
        "posted_at": NOW - timedelta(days=1),
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "description": "Build APIs in Python.",
        "tags": ["Python"],
        "also_on": [],
    }
    data.update(overrides)
    return Job.model_validate(data)


def make_profile(**overrides: object) -> Profile:
    data: dict[str, object] = {
        "id": "backend-lead",
        "name": "Backend Lead",
        "profile_version": 1,
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["India", "APAC", "Worldwide"],
        "role_tiers": [
            RoleTier(points=40, titles=["Tech Lead", "Staff Engineer"]),
            RoleTier(points=30, titles=["Senior Software Engineer"]),
            RoleTier(points=18, titles=["Senior SRE"]),
            RoleTier(points=10, titles=["Backend Engineer"]),
        ],
        "skills": [
            Skill(name="Python", weight=10),
            Skill(
                name="Go",
                weight=5,
                aliases=["golang"],
                case_sensitive=True,
                require_near=["backend", "golang", "developer"],
            ),
            Skill(
                name="Distributed systems",
                weight=3,
                aliases=["distributed computing"],
            ),
            Skill(
                name="LLM",
                weight=3,
                aliases=["LLMs", "AI agents", "OpenAI"],
                scope="title_tags",
            ),
        ],
        "skills_saturation": 14,
        "exclude": Exclude(
            roles=["Frontend", "Full-stack", "Java"],
            levels=["Principal", "Head of"],
            title_languages=["PHP"],
        ),
        "primary_languages": ["Python", "Go"],
        "scoring": Scoring(),
        "min_fit": 45,
    }
    data.update(overrides)
    return Profile.model_validate(data)
