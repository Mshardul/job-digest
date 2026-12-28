from __future__ import annotations

from datetime import UTC, datetime, timedelta

from job_digest.processing.duplicates import changed_marks
from job_digest.storage.base import DuplicateRow

START = datetime(2026, 11, 1, tzinfo=UTC)
WINDOW = timedelta(days=30)


def _row(
    job_id: int,
    posted: timedelta = timedelta(),
    seen: int = 0,
    company: str = "acme",
    title: str = "Backend Engineer",
    duplicate_of: int | None = None,
) -> DuplicateRow:
    return DuplicateRow(
        id=job_id,
        company_normalized=company,
        title=title,
        posted_at=START + posted,
        first_seen_at=START + timedelta(hours=seen),
        duplicate_of=duplicate_of,
    )


def test_copy_points_at_first_seen() -> None:
    rows = [_row(1, seen=2), _row(2, seen=1), _row(3, seen=3)]
    assert changed_marks(rows, WINDOW) == {1: 2, 3: 2}


def test_tie_goes_to_lower_id() -> None:
    assert changed_marks([_row(8), _row(5)], WINDOW) == {8: 5}


def test_window_limit() -> None:
    late = timedelta(days=30, seconds=1)
    rows = [
        _row(1),
        _row(2, posted=timedelta(days=30), seen=1),
        _row(3, posted=late, seen=2),
        _row(4, posted=late + timedelta(days=1), seen=3),
    ]
    assert changed_marks(rows, WINDOW) == {2: 1, 4: 3}


def test_later_seen_older_posting() -> None:
    rows = [
        _row(1, posted=timedelta(days=40)),
        _row(2, posted=timedelta(days=30), seen=1),
        _row(3, posted=timedelta(days=9), seen=2),
    ]
    assert changed_marks(rows, WINDOW) == {2: 1}


def test_cleaned_titles_match() -> None:
    rows = [_row(1), _row(2, seen=1, title="Backend Engineer (Remote)")]
    assert changed_marks(rows, WINDOW) == {2: 1}


def test_empty_company_or_title_is_never_a_copy() -> None:
    rows = [
        _row(1, company=""),
        _row(2, company=""),
        _row(3, title="(Remote)"),
        _row(4, title="(Remote)"),
    ]
    assert changed_marks(rows, WINDOW) == {}


def test_stale_mark_is_cleared() -> None:
    rows = [_row(1), _row(2, seen=1, title="Data Engineer", duplicate_of=1)]
    assert changed_marks(rows, WINDOW) == {2: None}


def test_unchanged_marks_are_not_returned() -> None:
    rows = [_row(1), _row(2, seen=1, duplicate_of=1)]
    assert changed_marks(rows, WINDOW) == {}
