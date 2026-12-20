from __future__ import annotations

from pathlib import Path

import pytest

from job_digest.storage.schema import alembic_ini_path


def test_alembic_ini_resolves_from_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    (tmp_path / "migrations").mkdir()
    monkeypatch.chdir(tmp_path)
    assert alembic_ini_path() == tmp_path / "alembic.ini"
