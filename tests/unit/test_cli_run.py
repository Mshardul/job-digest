from __future__ import annotations

import pytest

from job_digest.cli import main


def test_dry_run_refuses_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = main(["dry-run"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_run_stops_naming_missing_env_vars(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in [
        "DATABASE_URL",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "NOTIFY_TO",
        "JOB_DIGEST_PROFILE",
    ]:
        monkeypatch.delenv(name, raising=False)
    code = main(["run"])
    captured = capsys.readouterr()
    assert code == 1
    assert "DATABASE_URL" in captured.err or "Missing required" in captured.err
