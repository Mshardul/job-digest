from __future__ import annotations

import pytest

from job_digest.cli import main


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "job-digest" in out
    assert "validate-profile" in out
    assert "fetch" in out
    assert "preview" in out
    assert "send" in out


def test_missing_command_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    captured = capsys.readouterr()
    assert exc.value.code == 2
    assert "job-digest" in captured.out + captured.err


@pytest.mark.parametrize("argv", [["explain", "1"], ["funnel"]])
def test_inspection_commands_refuse_in_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(argv) == 2
    assert "refuses to run in GitHub Actions" in capsys.readouterr().err
