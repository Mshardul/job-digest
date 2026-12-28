"""Good and bad verdict counts, to guide tuning of one profile."""

from __future__ import annotations

from collections.abc import Sequence

from job_digest.storage.base import SentRow


def _band(score: int | None) -> int:
    """The lowest score of the band, or -1 when no score is stored."""
    # A full score joins the band below rather than making one of its own.
    return -1 if score is None else min(score // 10 * 10, 90)


def _band_label(low: int) -> str:
    if low < 0:
        return "unknown"
    return f"{low}-{100 if low == 90 else low + 9}"


def _block(title: str, pairs: Sequence[tuple[str, str]]) -> list[str]:
    """One line per label, in the order the labels first appear."""
    counts: dict[str, dict[str, int]] = {}
    for label, verdict in pairs:
        counts.setdefault(label, {"good": 0, "bad": 0})[verdict] += 1
    return [f"  {title}"] + [
        f"    {label:<8} good {count['good']}  bad {count['bad']}"
        for label, count in counts.items()
    ]


def format_feedback(profile_id: str, rows: Sequence[SentRow]) -> list[str]:
    marked = [(row, row.verdict) for row in rows if row.verdict]
    if not marked:
        return [f"{profile_id}: no verdicts yet"]
    good = sum(verdict == "good" for _, verdict in marked)
    bands = sorted(
        ((_band(row.score), verdict) for row, verdict in marked), reverse=True
    )
    tiers = sorted(
        ((row.matched_tier, verdict) for row, verdict in marked),
        key=lambda pair: -1 if pair[0] is None else pair[0],
        reverse=True,
    )
    skills = sorted(
        ((skill, verdict) for row, verdict in marked for skill in row.skills),
        key=lambda pair: pair[0].lower(),
    )
    return [
        f"{profile_id}: good {good}  bad {len(marked) - good}",
        *_block("score", [(_band_label(low), verdict) for low, verdict in bands]),
        *_block(
            "role tier",
            [("none" if t is None else str(t), verdict) for t, verdict in tiers],
        ),
        *_block("skill", skills),
    ]
