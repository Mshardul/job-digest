"""Turns sent jobs into the rows the tracker page shows."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from job_digest.config.profile import Profile
from job_digest.storage.base import SentRow

# Days since applying mean nothing until an application is out.
NOT_APPLIED = frozenset({"new", "saved", "skipped"})


def _web_link(url: str) -> str | None:
    try:
        scheme = urlsplit(url).scheme
    except ValueError:
        return None
    return url if scheme in ("http", "https") else None


def table_rows(
    rows: Sequence[SentRow], profiles: Sequence[Profile], now: datetime
) -> list[dict[str, Any]]:
    """Newest first, with dates in each profile's timezone."""
    known = {profile.id: profile for profile in profiles}
    table: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: (r.sent_at, r.job_id), reverse=True):
        # History outlives a profile that was removed from the file.
        profile = known.get(row.profile_id)
        zone = ZoneInfo(profile.timezone) if profile else UTC
        applied_days = None
        if row.applied_at and row.status not in NOT_APPLIED:
            today = now.astimezone(zone).date()
            applied_days = (today - row.applied_at.astimezone(zone).date()).days
        scored = None
        if row.evaluated_at:
            scored = row.evaluated_at.astimezone(zone).date().isoformat()
        table.append(
            {
                "user_id": row.user_id,
                "profile_id": row.profile_id,
                "profile": profile.name if profile else row.profile_id,
                "job_id": row.job_id,
                "sent": row.sent_at.astimezone(zone).date().isoformat(),
                "title": row.title,
                "company": row.company,
                "url": _web_link(row.apply_url),
                "score": row.score,
                "verdict": row.verdict,
                "status": row.status,
                "note": row.note,
                "applied_days": applied_days,
                "tier": row.matched_tier,
                "skills": row.skills,
                "breakdown": row.breakdown,
                "profile_version": row.profile_version,
                "scored": scored,
            }
        )
    return table
