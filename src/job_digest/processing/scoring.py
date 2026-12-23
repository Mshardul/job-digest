"""Role and skills scoring."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from job_digest.config.profile import Profile, Skill
from job_digest.models.job import Job
from job_digest.processing.languages import language_penalty_applies
from job_digest.processing.normalize import normalize_title
from job_digest.processing.regions import is_region_eligible, resolve_regions
from job_digest.processing.text import contains_term, find_term

NICE_TO_HAVE = re.compile(r"nice to have|bonus|preferred", re.IGNORECASE)
NEAR_WINDOW = 40


@dataclass
class SkillMatch:
    name: str
    location: Literal["title_tags", "description", "nice_to_have"]
    factor: float


@dataclass
class ScoreResult:
    role_points: int
    matched_tier: int | None
    skills: list[SkillMatch]
    fit: int
    score: int
    breakdown: dict[str, Any] = field(default_factory=dict)


def _terms(skill: Skill) -> list[str]:
    return [skill.name, *skill.aliases]


def _near_ok(text: str, match_start: int, match_end: int, skill: Skill) -> bool:
    required = skill.require_near
    if not required:
        return True
    needles = [required] if isinstance(required, str) else list(required)
    window = text[max(0, match_start - NEAR_WINDOW) : match_end + NEAR_WINDOW]
    return any(contains_term(window, needle) for needle in needles)


def _field_match(skill: Skill, text: str) -> bool:
    return _field_match_start(skill, text) is not None


def _in_nice_span(text: str, match_start: int, nice: re.Match[str]) -> bool:
    sentence_start = max(
        text.rfind(".", 0, nice.start()),
        text.rfind("!", 0, nice.start()),
        text.rfind("?", 0, nice.start()),
    )
    span_start = 0 if sentence_start < 0 else sentence_start + 1
    ends = [
        index
        for index in (
            text.find(".", nice.end()),
            text.find("!", nice.end()),
            text.find("?", nice.end()),
        )
        if index >= 0
    ]
    span_end = min(ends) if ends else len(text)
    return span_start <= match_start <= span_end


def _field_match_start(skill: Skill, text: str) -> int | None:
    for term in _terms(skill):
        found = find_term(text, term, case_sensitive=skill.case_sensitive)
        if found and _near_ok(text, found.start(), found.end(), skill):
            return found.start()
    return None


def skill_matches_text(skill: Skill, job: Job) -> bool:
    return _locate_skill(skill, job) is not None


def _locate_skill(skill: Skill, job: Job) -> SkillMatch | None:
    title_tags = " ".join([job.title, *job.tags])
    if _field_match(skill, title_tags):
        return SkillMatch(skill.name, "title_tags", 1.0)
    if skill.scope == "title_tags":
        return None
    match_start = _field_match_start(skill, job.description)
    if match_start is not None:
        nice = NICE_TO_HAVE.search(job.description)
        if nice is not None and _in_nice_span(job.description, match_start, nice):
            return SkillMatch(skill.name, "nice_to_have", 0.25)
        return SkillMatch(skill.name, "description", 0.5)
    return None


def _role_fit(job: Job, profile: Profile) -> tuple[int, int | None]:
    # Computed here, so rows stored by older rules are read correctly.
    title = normalize_title(job.title)
    best_points = 0
    matched: int | None = None
    for tier in profile.role_tiers:
        for raw_title in tier.titles:
            needle = normalize_title(raw_title)
            if contains_term(title, needle):
                if tier.points > best_points:
                    best_points = tier.points
                    matched = tier.points
                break
    return best_points, matched


def _region_known(job: Job, profile: Profile) -> bool:
    regions, _source = resolve_regions(job)
    return bool(regions) and is_region_eligible(regions, profile.eligible_regions)


def _pay_listed(job: Job) -> bool:
    return (
        job.pay_min is not None
        or job.pay_max is not None
        or bool(job.pay_raw and job.pay_raw.strip())
    )


def score_job(job: Job, profile: Profile) -> ScoreResult:
    role_points, matched_tier = _role_fit(job, profile)
    matches: list[SkillMatch] = []
    matched_weight = 0.0
    for skill in profile.skills:
        located = _locate_skill(skill, job)
        if located is None:
            continue
        matches.append(located)
        matched_weight += skill.weight * located.factor

    saturation = profile.skills_saturation or 1.0
    skills_cap = profile.scoring.skills_fit
    skills_fit = int(skills_cap * min(1.0, matched_weight / saturation))
    penalty = (
        profile.scoring.language_penalty
        if language_penalty_applies(job, profile.primary_languages)
        else 0
    )
    fit = max(0, min(80, role_points + skills_fit - penalty))
    region_points = profile.scoring.region_known if _region_known(job, profile) else 0
    pay_points = profile.scoring.pay_listed if _pay_listed(job) else 0
    completeness = region_points + pay_points
    total = fit + completeness
    breakdown = {
        "role_points": role_points,
        "matched_tier": matched_tier,
        "skills": [
            {"name": item.name, "location": item.location, "factor": item.factor}
            for item in matches
        ],
        "skills_fit": skills_fit,
        "region_known": region_points,
        "pay_listed": pay_points,
        "completeness": completeness,
        "language_penalty": penalty,
        "fit": fit,
        "total": total,
    }
    return ScoreResult(
        role_points=role_points,
        matched_tier=matched_tier,
        skills=matches,
        fit=fit,
        score=total,
        breakdown=breakdown,
    )
