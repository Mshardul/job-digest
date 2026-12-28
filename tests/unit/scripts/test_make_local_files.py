from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import Repo


def add_examples(repo: Repo) -> None:
    (repo.root / ".env.example").write_text("example env")
    (repo.root / "profile.example.yaml").write_text("example profile")


def add_local_files(repo: Repo, *, skip: str = "") -> None:
    for name in (".env", "profile.yaml"):
        if name != skip:
            (repo.root / name).write_text("SENTINEL")


def test_init_creates_private_files(repo: Repo) -> None:
    add_examples(repo)

    assert repo.run("init").returncode == 0

    assert (repo.root / ".env").read_text() == "example env"
    assert (repo.root / "profile.yaml").read_text() == "example profile"
    for name in (".env", "profile.yaml"):
        assert (repo.root / name).stat().st_mode & 0o777 == 0o600


def test_init_never_overwrites(repo: Repo) -> None:
    add_examples(repo)
    (repo.root / ".env").write_text("mine")

    assert repo.run("init").returncode == 0

    assert (repo.root / ".env").read_text() == "mine"


def test_init_does_not_write_through_a_dangling_link(repo: Repo) -> None:
    add_examples(repo)
    (repo.root / ".env").symlink_to(repo.root / "elsewhere")

    repo.run("init")

    assert not (repo.root / "elsewhere").exists()


def test_init_fails_without_example(repo: Repo) -> None:
    assert repo.run("init").returncode != 0
    assert not (repo.root / ".env").exists()


def test_doctor_passes_without_optional_items(repo: Repo) -> None:
    add_local_files(repo)

    result = repo.run("doctor")

    assert result.returncode == 0
    assert "missing private/answers.yaml" in result.stdout
    assert "SENTINEL" not in result.stdout + result.stderr


@pytest.mark.parametrize("missing", [".env", "profile.yaml", "uv"])
def test_doctor_fails_when_required_item_missing(repo: Repo, missing: str) -> None:
    if missing == "uv" and Path("/usr/bin/uv").exists():
        pytest.skip("uv is installed system-wide")
    add_local_files(repo, skip=missing)
    if missing == "uv":
        (repo.bin / "uv").unlink()

    result = repo.run("doctor")

    assert result.returncode != 0
    assert f"missing {missing}" in result.stdout


def test_doctor_hides_gh_account(repo: Repo) -> None:
    repo.stub("gh", 'echo "Logged in as SENTINEL"; echo SENTINEL >&2')

    result = repo.run("doctor")

    assert "SENTINEL" not in result.stdout + result.stderr
