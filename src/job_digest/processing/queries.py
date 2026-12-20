"""Himalayas query lists derived from profiles."""

from __future__ import annotations

from job_digest.config.profile import Profile


def himalayas_queries(profile: Profile, common: list[str]) -> list[str]:
    tiers = sorted(profile.role_tiers, key=lambda tier: tier.points, reverse=True)
    queries = list(common)
    for tier in tiers:
        queries.extend(tier.titles)
    top_title = tiers[0].titles[0]
    top_skills = sorted(profile.skills, key=lambda skill: skill.weight, reverse=True)[
        :2
    ]
    for skill in top_skills:
        queries.append(f"{skill.name} {top_title}")
    return _dedupe(queries)


def union_queries(query_lists: list[list[str]]) -> list[str]:
    queries = [query for query_list in query_lists for query in query_list]
    return _dedupe(queries)


def _dedupe(queries: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for query in queries:
        key = query.casefold().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(query)
    return unique
