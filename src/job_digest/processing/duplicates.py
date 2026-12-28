"""Work out which stored listings are copies of another."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta

from job_digest.processing.normalize import normalize_title
from job_digest.storage.base import DuplicateRow


def changed_marks(
    rows: Iterable[DuplicateRow], window: timedelta
) -> dict[int, int | None]:
    """Each row whose `duplicate_of` differs from what it should be.

    The first listing seen is the original, so newer rows never move older marks.
    """
    originals: dict[tuple[str, str], list[DuplicateRow]] = {}
    changes: dict[int, int | None] = {}
    for row in sorted(rows, key=lambda item: (item.first_seen_at, item.id)):
        key = row.company_normalized, normalize_title(row.title)
        original = None
        if all(key):
            known = originals.setdefault(key, [])
            original = next(
                (
                    item.id
                    for item in known
                    if abs(row.posted_at - item.posted_at) <= window
                ),
                None,
            )
            if original is None:
                known.append(row)
        if original != row.duplicate_of:
            changes[row.id] = original
    return changes
