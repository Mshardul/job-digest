from __future__ import annotations

import socket
from pathlib import Path

import pytest

from job_digest.cli import main, open_tracker
from job_digest.web.tracker_source import TrackerUnavailable


def test_refuses_in_actions(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["web"], env={"GITHUB_ACTIONS": "true"}) == 2
    assert "web refuses to run in GitHub Actions" in capsys.readouterr().err


def test_busy_port_names_the_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = str(taken.getsockname()[1])
        code = main(
            ["web", "--port", port, "--answers", str(tmp_path / "a.yaml")], env={}
        )
    assert code == 1
    assert "--port" in capsys.readouterr().err


@pytest.mark.parametrize("old", ["tracker", "wingman-web"])
def test_old_commands_are_gone(old: str) -> None:
    with pytest.raises(SystemExit):
        main([old], env={})


def test_opening_names_a_missing_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(TrackerUnavailable, match="DATABASE_URL"):
        open_tracker()


def test_opening_needs_a_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'x.db'}")
    monkeypatch.delenv("JOB_DIGEST_PROFILE", raising=False)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(TrackerUnavailable):
        open_tracker()
    assert not (tmp_path / "x.db").exists()
