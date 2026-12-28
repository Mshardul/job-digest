from __future__ import annotations

import pytest

from .conftest import Repo


def sent(repo: Repo) -> bool:
    return ["uv", "run", "job-digest", "send"] in repo.calls()


def test_send_after_typing_name(repo: Repo) -> None:
    assert repo.run("send", tty_input="send\n").returncode == 0
    assert sent(repo)


@pytest.mark.parametrize("typed", ["y\n", "\n", "SEND\n", None])
def test_send_refused(repo: Repo, typed: str | None) -> None:
    assert repo.run("send", tty_input=typed).returncode != 0
    assert not sent(repo)


@pytest.mark.parametrize("flag", ["-i", "-k"])
def test_refusal_holds_when_make_ignores_errors(repo: Repo, flag: str) -> None:
    repo.run(flag, "send", tty_input="no\n")

    assert not sent(repo)


def test_piped_answer_is_refused(repo: Repo) -> None:
    result = repo.run("send", pipe_input="send\n")

    assert result.returncode != 0
    assert not sent(repo)


def test_daily_refused_before_fetch(repo: Repo) -> None:
    repo.run("daily", tty_input="no\n")

    assert [call[3] for call in repo.calls()] == ["validate-profile"]


def test_daily_sends_after_partial_fetch_and_fails(repo: Repo) -> None:
    repo.stub("uv", 'case "$*" in *fetch*) exit 3;; esac')

    result = repo.run("daily", tty_input="daily\n")

    assert sent(repo)
    assert result.returncode != 0
