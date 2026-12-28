from __future__ import annotations

import subprocess

import pytest

from .conftest import Repo

ORIGIN = "https://github.com/me/job-digest.git"


def set_origin(repo: Repo, url: str = ORIGIN) -> None:
    for args in (["init", "-q"], ["remote", "add", "origin", url]):
        subprocess.run(["git", "-C", str(repo.root), *args], check=True)


def gh_calls(repo: Repo) -> list[list[str]]:
    return [call for call in repo.calls() if call[0] == "gh"]


@pytest.mark.parametrize(
    "url",
    [
        ORIGIN,
        "https://github.com/me/job-digest",
        "git@github.com:me/job-digest.git",
        "git@github-alias:me/job-digest.git",
        "ssh://git@github.com/me/job-digest.git",
    ],
)
def test_trigger_uses_origin_repo(repo: Repo, url: str) -> None:
    set_origin(repo, url)

    assert repo.run("trigger", tty_input="trigger\n").returncode == 0

    assert repo.calls()[-1] == [
        "gh", "workflow", "run", "digest.yml", "--repo", "me/job-digest"
    ]  # fmt: skip


def test_trigger_refused(repo: Repo) -> None:
    set_origin(repo)

    assert repo.run("trigger", tty_input="no\n").returncode != 0
    assert gh_calls(repo) == []


def test_trigger_without_origin(repo: Repo) -> None:
    result = repo.run("trigger", tty_input="trigger\n")

    assert result.returncode != 0
    assert "origin" in result.stderr
    assert gh_calls(repo) == []


def test_push_profile_uploads_after_validation(repo: Repo) -> None:
    set_origin(repo)
    (repo.root / "profile.yaml").write_text("fake: 1")
    repo.stub("gh", "cat > uploaded")

    result = repo.run("push-profile", tty_input="push-profile\n")

    assert result.returncode == 0
    assert (repo.root / "uploaded").read_text() == "fake: 1"
    assert "me/job-digest" in result.stderr
    assert repo.calls() == [
        ["uv", "run", "job-digest", "validate-profile"],
        ["gh", "secret", "set", "JOB_DIGEST_PROFILE", "--repo", "me/job-digest"],
    ]


def test_push_profile_without_file(repo: Repo) -> None:
    set_origin(repo)

    result = repo.run("push-profile", tty_input="push-profile\n")

    assert result.returncode != 0
    assert "profile.yaml" in result.stderr
    assert repo.calls() == []


def test_push_profile_invalid_profile(repo: Repo) -> None:
    set_origin(repo)
    (repo.root / "profile.yaml").write_text("fake: 1")
    repo.stub("uv", "exit 1")

    assert repo.run("push-profile", tty_input="push-profile\n").returncode != 0
    assert gh_calls(repo) == []


def test_push_profile_refused(repo: Repo) -> None:
    set_origin(repo)
    (repo.root / "profile.yaml").write_text("fake: 1")

    assert repo.run("push-profile", tty_input="no\n").returncode != 0
    assert gh_calls(repo) == []


def test_logs_without_runs(repo: Repo) -> None:
    set_origin(repo)

    result = repo.run("logs")

    assert "no digest run yet" in result.stderr
    assert len(gh_calls(repo)) == 1


@pytest.mark.parametrize(
    ("status", "with_log"), [("completed", True), ("in_progress", False)]
)
def test_logs_shows_latest_run(repo: Repo, status: str, with_log: bool) -> None:
    set_origin(repo)
    repo.stub("gh", f'case "$2" in list) echo "42 {status}";; esac')

    assert repo.run("logs").returncode == 0

    view = repo.calls()[-1]
    assert view[:4] == ["gh", "run", "view", "42"]
    assert ("--log" in view) is with_log
