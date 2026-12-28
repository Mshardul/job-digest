from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from job_digest.storage.base import SentRow
from job_digest.tracker.feedback import format_feedback


def row(**changes: Any) -> SentRow:
    values: dict[str, Any] = {
        "user_id": "me",
        "profile_id": "a",
        "job_id": 1,
        "sent_at": datetime(2026, 1, 1, tzinfo=UTC),
        "title": "Tech Lead",
        "company": "Acme",
        "apply_url": "https://example.test/1",
        "score": 70,
        "matched_tier": 40,
        "skills": ["Python"],
        "verdict": "good",
        "status": "new",
        "note": "",
        "applied_at": None,
    }
    return SentRow(**{**values, **changes})


def test_counts_verdicts_by_band_tier_and_skill() -> None:
    lines = format_feedback(
        "a",
        [
            row(score=70, skills=["Python", "AWS"]),
            row(score=79, verdict="bad", matched_tier=30),
            row(score=100),
            row(score=None, matched_tier=None, skills=[], verdict="bad"),
            row(score=50, verdict=None, skills=["Rust"]),
        ],
    )

    assert lines == [
        "a: good 2  bad 2",
        "  score",
        "    90-100   good 1  bad 0",
        "    70-79    good 1  bad 1",
        "    unknown  good 0  bad 1",
        "  role tier",
        "    40       good 2  bad 0",
        "    30       good 0  bad 1",
        "    none     good 0  bad 1",
        "  skill",
        "    AWS      good 1  bad 0",
        "    Python   good 2  bad 1",
    ]


def test_no_verdicts_prints_one_line() -> None:
    assert format_feedback("a", [row(verdict=None)]) == ["a: no verdicts yet"]
    assert format_feedback("a", []) == ["a: no verdicts yet"]
