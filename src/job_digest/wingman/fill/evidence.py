"""Session-scoped private evidence storage with age-based purge."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

_SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class EvidenceError(ValueError):
    """An evidence path escaped its session directory or used an invalid id."""


class EvidenceStore:
    def __init__(
        self,
        root: Path,
        session_id: str,
        clock: Callable[[], datetime],
    ) -> None:
        if not _SAFE_SESSION_ID.match(session_id):
            raise EvidenceError(f"invalid session id: {session_id!r}")
        self._root = root
        self._session_id = session_id
        self._clock = clock

    @property
    def root(self) -> Path:
        return self._root

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def session_dir(self) -> Path:
        return self._root / self._session_id

    def write(self, name: str, data: bytes | str) -> Path:
        """Write ``data`` under ``root/<session_id>/``, rejecting escaping paths."""
        if not name or "\x00" in name:
            raise EvidenceError("evidence name must not be empty")
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise EvidenceError("evidence name must stay inside the session directory")
        base = self.session_dir.resolve()
        target = (base / rel).resolve()
        if not target.is_relative_to(base) or target == base:
            raise EvidenceError("evidence name must stay inside the session directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            target.write_bytes(data)
        else:
            target.write_text(data, encoding="utf-8")
        # Stamp mtime from the injected clock so purge tests stay deterministic.
        ts = self._clock().timestamp()
        os.utime(target, (ts, ts))
        return target

    def purge(self, max_age_days: int = 30) -> int:
        """Delete files older than ``max_age_days`` and remove empty folders."""
        if not self._root.exists():
            return 0
        root_resolved = self._root.resolve()
        cutoff = self._clock().timestamp() - max_age_days * 86400
        removed = 0
        for current, dirnames, filenames in os.walk(
            root_resolved, topdown=False, followlinks=False
        ):
            current_path = Path(current)
            for filename in filenames:
                file_path = current_path / filename
                if file_path.is_symlink():
                    continue
                if not file_path.resolve().is_relative_to(root_resolved):
                    continue
                if file_path.stat().st_mtime < cutoff:
                    file_path.unlink()
                    removed += 1
            for dirname in dirnames:
                dir_path = current_path / dirname
                if dir_path.is_symlink():
                    continue
                if not dir_path.resolve().is_relative_to(root_resolved):
                    continue
                try:
                    dir_path.rmdir()
                except OSError:
                    pass
        return removed
