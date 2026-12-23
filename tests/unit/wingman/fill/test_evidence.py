from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_digest.wingman.fill.evidence import EvidenceError, EvidenceStore


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: int) -> None:
        self.now += timedelta(**kwargs)


def test_write_stays_inside_session_root(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    clock = FakeClock(datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    store = EvidenceStore(root, "session-1", clock)
    path = store.write("error.png", b"png-bytes")
    assert path == root / "session-1" / "error.png"
    assert path.read_bytes() == b"png-bytes"


@pytest.mark.parametrize(
    "bad_name", ["../escape.txt", "a/../../escape.txt", "/abs.txt"]
)
def test_write_refuses_escaping_or_absolute_names(
    tmp_path: Path, bad_name: str
) -> None:
    root = tmp_path / "evidence"
    clock = FakeClock(datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    store = EvidenceStore(root, "session-1", clock)
    with pytest.raises(EvidenceError):
        store.write(bad_name, b"data")


def test_purge_removes_old_files_keeps_recent_and_cleans_empty_dirs(
    tmp_path: Path,
) -> None:
    root = tmp_path / "evidence"
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")

    clock = FakeClock(datetime(2026, 11, 1, 12, 0, tzinfo=UTC))
    old_store = EvidenceStore(root, "old-session", clock)
    old_file = old_store.write("old.png", b"old")

    clock.advance(days=2)
    recent_store = EvidenceStore(root, "recent-session", clock)
    recent_file = recent_store.write("recent.png", b"recent")

    clock.advance(days=29)  # old=31d, recent=29d
    removed = recent_store.purge(max_age_days=30)

    assert removed == 1
    assert not old_file.exists()
    assert not (root / "old-session").exists()
    assert recent_file.exists()
    assert outside.exists()


def test_purge_ignores_symlinks_pointing_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")

    clock = FakeClock(datetime(2026, 11, 1, 12, 0, tzinfo=UTC))
    store = EvidenceStore(root, "s1", clock)
    session_dir = root / "s1"
    session_dir.mkdir(parents=True, exist_ok=True)
    link = session_dir / "link.txt"
    link.symlink_to(outside)

    clock.advance(days=40)
    store.purge(max_age_days=30)
    assert outside.exists()
