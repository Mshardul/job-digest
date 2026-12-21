"""Himalayas query lists derived from profiles."""

from __future__ import annotations

from job_digest.config.profile import Profile

COUNTRY_MARK = "|country="
# Eligible regions that are not one country, so Himalayas cannot filter on them.
NOT_COUNTRIES = frozenset(
    {
        "worldwide",
        "anywhere",
        "global",
        "remote",
        "apac",
        "asia",
        "south asia",
        "emea",
        "europe",
        "eu",
        "latam",
        "latin america",
        "north america",
        "africa",
    }
)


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
    countries = [
        region
        for region in profile.eligible_regions
        if region.strip().casefold() not in NOT_COUNTRIES
    ]
    if not countries:
        return _dedupe(queries)
    filtered = [
        f"{query}{COUNTRY_MARK}{country}"
        for country in countries
        for query in _dedupe(queries)
    ]
    # A few unfiltered searches still find jobs that name no country.
    return _dedupe([*filtered, *common, top_title])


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
