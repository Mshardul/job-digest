from __future__ import annotations

from job_digest.processing.scoring import score_job
from tests.unit.processing.helpers import make_job, make_profile


def test_role_tier_highest_match_wins() -> None:
    profile = make_profile()
    job = make_job(
        title="Staff Engineer",
        title_normalized="staff engineer",
    )
    result = score_job(job, profile)
    assert result.role_points == 40
    assert result.matched_tier == 40


def test_title_with_no_tier_gets_zero_role_points() -> None:
    profile = make_profile()
    job = make_job(
        title="Product Designer",
        title_normalized="product designer",
        tags=[],
        description="Figma and research.",
    )
    result = score_job(job, profile)
    assert result.role_points == 0
    assert result.matched_tier is None


def test_skill_location_factors() -> None:
    profile = make_profile()
    title_job = make_job(title="Python Engineer", title_normalized="python engineer")
    desc_job = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="You will write Python services.",
    )
    nice_job = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Python is nice to have.",
    )
    title_match = next(
        s for s in score_job(title_job, profile).skills if s.name == "Python"
    )
    desc_match = next(
        s for s in score_job(desc_job, profile).skills if s.name == "Python"
    )
    nice_match = next(
        s for s in score_job(nice_job, profile).skills if s.name == "Python"
    )
    assert title_match.factor == 1.0
    assert desc_match.factor == 0.5
    assert nice_match.factor == 0.25


def test_nice_to_have_factor_uses_match_span() -> None:
    profile = make_profile()
    required = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="You will write Python services. Kubernetes is a bonus.",
    )
    later = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Required: Go. Nice to have: Python.",
    )
    required_match = next(
        s for s in score_job(required, profile).skills if s.name == "Python"
    )
    later_match = next(
        s for s in score_job(later, profile).skills if s.name == "Python"
    )
    assert required_match.factor == 0.5
    assert later_match.factor == 0.25


def test_required_skill_after_nice_to_have_sentence_keeps_description_factor() -> None:
    profile = make_profile()
    job = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Nice to have: snacks. Required: Python and Redis.",
    )
    match = next(s for s in score_job(job, profile).skills if s.name == "Python")
    assert match.factor == 0.5


def test_skill_counts_once() -> None:
    profile = make_profile()
    job = make_job(
        title="Python Engineer",
        title_normalized="python engineer",
        tags=["Python"],
        description="Python everywhere.",
    )
    matches = [s for s in score_job(job, profile).skills if s.name == "Python"]
    assert len(matches) == 1
    assert matches[0].factor == 1.0


def test_saturation_caps_skills_fit_at_40() -> None:
    profile = make_profile(skills_saturation=5)
    job = make_job(
        title="Python Engineer",
        title_normalized="python engineer",
        tags=["Python", "Go"],
        description="Python and Go backend work.",
    )
    result = score_job(job, profile)
    assert result.breakdown["skills_fit"] == 40


def test_skills_alone_cannot_reach_min_fit() -> None:
    profile = make_profile()
    job = make_job(
        title="Product Designer",
        title_normalized="product designer",
        tags=["Python"],
        description="Python, Go backend, distributed systems.",
    )
    result = score_job(job, profile)
    assert result.role_points == 0
    assert result.fit <= 40
    assert result.fit < profile.min_fit


def test_go_needs_case_and_backend_context() -> None:
    profile = make_profile()
    go_to_market = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Help with go-to-market planning.",
    )
    bare_go = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="We use Go.",
    )
    backend_go = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Go backend services.",
    )
    assert all(skill.name != "Go" for skill in score_job(go_to_market, profile).skills)
    assert all(skill.name != "Go" for skill in score_job(bare_go, profile).skills)
    assert any(skill.name == "Go" for skill in score_job(backend_go, profile).skills)


def test_vendor_alias_scope_title_tags() -> None:
    profile = make_profile()
    description_only = make_job(
        title="Backend Engineer",
        title_normalized="backend engineer",
        tags=[],
        description="Our company uses OpenAI internally.",
    )
    in_title = make_job(
        title="OpenAI Backend Engineer",
        title_normalized="openai backend engineer",
        tags=[],
        description="Build APIs.",
    )
    assert all(
        skill.name != "LLM" for skill in score_job(description_only, profile).skills
    )
    assert any(skill.name == "LLM" for skill in score_job(in_title, profile).skills)
