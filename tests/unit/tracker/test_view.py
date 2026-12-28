from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from job_digest.config.profile import Profile
from job_digest.storage.base import SentRow
from job_digest.tracker.view import table_rows

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)


def profile(timezone: str = "Asia/Kolkata") -> Profile:
    return Profile.model_validate(
        {
            "id": "a",
            "name": "Backend",
            "profile_version": 1,
            "user_id": "me",
            "timezone": timezone,
            "eligible_regions": ["Worldwide"],
            "min_fit": 45,
            "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
        }
    )


def sent(**changes: Any) -> SentRow:
    values: dict[str, Any] = {
        "user_id": "me",
        "profile_id": "a",
        "job_id": 1,
        "sent_at": datetime(2026, 1, 1, 23, 30, tzinfo=UTC),
        "title": "Tech Lead",
        "company": "Acme",
        "apply_url": "https://example.test/1",
        "score": 70,
        "matched_tier": 40,
        "skills": [],
        "verdict": None,
        "status": "new",
        "note": "",
        "applied_at": None,
    }
    return SentRow(**{**values, **changes})


def view(**changes: Any) -> dict[str, Any]:
    [row] = table_rows([sent(**changes)], [profile()], NOW)
    return row


def test_date_is_in_the_profile_timezone() -> None:
    assert view()["sent"] == "2026-01-02"
    assert view()["profile"] == "Backend"


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "data:text/html,x", "/relative", "http://["]
)
def test_only_web_links_are_clickable(url: str) -> None:
    assert view(apply_url=url)["url"] is None


def test_web_link_is_kept() -> None:
    assert view()["url"] == "https://example.test/1"


@pytest.mark.parametrize(
    ("status", "days"),
    [
        ("applied", 3),
        ("interviewing", 3),
        ("rejected", 3),
        ("saved", None),
        ("new", None),
        ("skipped", None),
    ],
)
def test_applied_days(status: str, days: int | None) -> None:
    row = view(status=status, applied_at=NOW - timedelta(days=3))
    assert row["applied_days"] == days


def test_never_applied_has_no_days() -> None:
    assert view(status="offer")["applied_days"] is None


def test_unknown_profile_shows_its_id_in_utc() -> None:
    row = view(profile_id="gone")
    assert (row["profile"], row["sent"]) == ("gone", "2026-01-01")


def test_missing_score_stays_missing() -> None:
    assert view(score=None)["score"] is None


def test_newest_first_across_users() -> None:
    rows = table_rows(
        [sent(job_id=1), sent(job_id=2, user_id="u2", sent_at=NOW)], [profile()], NOW
    )
    assert [row["job_id"] for row in rows] == [2, 1]


def test_score_detail_is_passed_on_and_dated_in_the_profile_timezone() -> None:
    row = view(
        breakdown={"total": 70},
        profile_version=3,
        evaluated_at=datetime(2026, 1, 1, 23, 30, tzinfo=UTC),
        skills=["Python"],
    )

    assert row["breakdown"] == {"total": 70}
    assert (row["profile_version"], row["scored"]) == (3, "2026-01-02")
    assert (row["tier"], row["skills"]) == (40, ["Python"])


def test_no_score_detail_stays_empty() -> None:
    row = view(score=None)

    assert (row["breakdown"], row["profile_version"], row["scored"]) == (
        None,
        None,
        None,
    )
