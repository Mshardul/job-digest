from __future__ import annotations

import socket
from pathlib import Path

import pytest

from job_digest.cli import main


def test_refuses_in_actions(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["wingman-web"], env={"GITHUB_ACTIONS": "true"}) == 2
    assert "GitHub Actions" in capsys.readouterr().err


def test_busy_port_names_the_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = str(taken.getsockname()[1])
        code = main(
            ["wingman-web", "--port", port, "--answers", str(tmp_path / "a.yaml")],
            env={},
        )
    assert code == 1
    assert "--port" in capsys.readouterr().err
