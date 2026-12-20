"""Region resolution and eligibility."""

from __future__ import annotations

import re
from typing import Literal

from job_digest.models.job import Job

WORLDWIDE_ALIASES = {"worldwide", "anywhere", "global", "remote"}

DESCRIPTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\b(?:us|usa|u\.s\.a?\.?|united states)\s+only\b", re.I),
        "United States",
    ),
    (re.compile(r"\buk\s+only\b", re.I), "United Kingdom"),
    (re.compile(r"\bcanada\s+only\b", re.I), "Canada"),
    (re.compile(r"\beu\s+only\b", re.I), "EU"),
    (re.compile(r"\bmust reside in\s+([A-Za-z][A-Za-z\s]+)", re.I), ""),
]


def resolve_regions(
    job: Job,
) -> tuple[list[str], Literal["structured", "description", "none"]]:
    if job.regions:
        return list(job.regions), "structured"

    found: list[str] = []
    for pattern, label in DESCRIPTION_PATTERNS:
        match = pattern.search(job.description)
        if not match:
            continue
        region = label or match.group(1).strip(" .")
        if region and region not in found:
            found.append(region)
    if found:
        return found, "description"
    return [], "none"


def is_region_eligible(regions: list[str], eligible: list[str]) -> bool:
    if not regions:
        return True
    eligible_norm = {item.strip().lower() for item in eligible}
    profile_worldwide = bool(eligible_norm & WORLDWIDE_ALIASES)
    for region in regions:
        key = region.strip().lower()
        if key in eligible_norm:
            return True
        if profile_worldwide and key in WORLDWIDE_ALIASES:
            return True
    return False
