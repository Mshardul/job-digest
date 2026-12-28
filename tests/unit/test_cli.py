from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
import yaml

from job_digest.cli import main

PROFILE = yaml.safe_dump(
    {
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Worldwide"],
        "min_fit": 45,
        "profiles": [
            {
                "id": "backend-lead",
                "name": "Backend Lead",
                "profile_version": 1,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
            }
        ],
    }
)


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


@pytest.mark.parametrize(
    "argv", [["funnel"], ["explain", "1"], ["export-review"]], ids=lambda a: a[0]
)
def test_read_only_commands_do_not_migrate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, argv: list[str]
) -> None:
    database = tmp_path / "empty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)
    monkeypatch.chdir(Path(__file__).resolve().parents[2])

    main(argv, env={})

    with sqlite3.connect(database) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master").fetchall()
    assert tables == []


@pytest.mark.parametrize(
    "argv", [["funnel"], ["explain", "1"], ["export-review"]], ids=lambda a: a[0]
)
def test_database_errors_do_not_name_the_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://u:p@secret-host.invalid/db"
    )
    monkeypatch.setenv("JOB_DIGEST_PROFILE", PROFILE)

    assert main(argv, env={}) == 1

    captured = capsys.readouterr()
    assert "secret-host" not in captured.out + captured.err
    assert "database error" in captured.err
