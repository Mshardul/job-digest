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


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        ("answer", ["answer"]),
        ("export-review", ["export-review"]),
        ("explain", ["explain", "1"]),
        ("funnel", ["funnel"]),
        ("dry-run", ["dry-run"]),
        ("preview", ["preview"]),
    ],
)
def test_commands_refuse_in_github_actions(
    capsys: pytest.CaptureFixture[str],
    command: str,
    argv: list[str],
) -> None:
    assert main(argv, env={"GITHUB_ACTIONS": "true"}) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{command} refuses to run in GitHub Actions" in captured.err


def test_explicit_env_overrides_ambient_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["funnel", "--runs", "0"], env={}) == 1
    assert "--runs must be at least 1" in capsys.readouterr().err


def test_omitted_env_reads_ambient_github_actions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["funnel"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "funnel refuses to run in GitHub Actions" in captured.err
