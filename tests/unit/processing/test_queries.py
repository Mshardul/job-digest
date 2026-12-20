from __future__ import annotations

from job_digest.config.profile import RoleTier, Skill
from job_digest.processing.queries import himalayas_queries, union_queries
from tests.unit.processing.helpers import make_profile


def test_profile_queries_mix_common_roles_and_top_skills() -> None:
    profile = make_profile()
    queries = himalayas_queries(
        profile,
        ["backend engineer", "tech lead"],
    )
    assert queries == [
        "backend engineer",
        "tech lead",
        "Staff Engineer",
        "Senior Software Engineer",
        "Senior SRE",
        "Python Tech Lead",
        "Go Tech Lead",
    ]


def test_skill_ties_keep_profile_order() -> None:
    profile = make_profile(
        skills=[
            Skill(name="Python", weight=10),
            Skill(name="Distributed systems", weight=3),
            Skill(name="LLM", weight=3),
        ]
    )
    queries = himalayas_queries(profile, ["backend engineer", "tech lead"])
    assert "Python Tech Lead" in queries
    assert "Distributed systems Tech Lead" in queries
    assert "LLM Tech Lead" not in queries


def test_top_role_title_is_first_title_of_highest_tier() -> None:
    profile = make_profile(
        role_tiers=[
            RoleTier(points=30, titles=["Senior Software Engineer"]),
            RoleTier(points=40, titles=["Engineering Manager", "Tech Lead"]),
        ],
        skills=[Skill(name="Python", weight=10)],
    )
    queries = himalayas_queries(profile, [])
    assert queries[0] == "Engineering Manager"
    assert "Python Engineering Manager" in queries


def test_union_queries_keeps_first_spelling() -> None:
    assert union_queries(
        [
            ["backend engineer", "Tech Lead"],
            ["tech lead", "Staff Engineer"],
        ]
    ) == ["backend engineer", "Tech Lead", "Staff Engineer"]
