from __future__ import annotations

import pytest

from .conftest import Repo

TARGETS = [
    "validate", "fetch", "preview", "preview-fresh", "send", "daily",
    "explain", "funnel", "dupes", "export-review", "feedback", "queries",
    "tracker", "wingman", "init", "doctor", "setup",
    "push-profile", "trigger", "logs",
    "format", "lint", "typecheck", "check",
    "test", "test-fast", "test-db", "test-db-stop",
]  # fmt: skip


def test_bare_make_prints_every_target(repo: Repo) -> None:
    result = repo.run()

    listed = [
        line.split()[0] for line in result.stdout.splitlines() if line.startswith("  ")
    ]
    assert sorted(listed) == sorted(TARGETS)
    assert repo.calls() == []


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["funnel", "RUNS=3"], ["funnel", "--runs", "3"]),
        (["queries"], ["queries"]),
        (["dupes"], ["dupes"]),
        (["dupes", "DAYS=60"], ["dupes", "--days", "60"]),
        (["tracker", "PORT=9000"], ["tracker", "--port", "9000"]),
        (["wingman"], ["wingman-web"]),
        (["feedback", "PROFILE=a"], ["feedback", "--profile", "a"]),
        (["export-review"], ["export-review"]),
        (
            ["explain", "JOB=https://x.example/j?a=1&b=2"],
            ["explain", "https://x.example/j?a=1&b=2"],
        ),
    ],
)
def test_app_target_calls_cli(repo: Repo, args: list[str], expected: list[str]) -> None:
    repo.run(*args)

    assert repo.calls()[-1] == ["uv", "run", "job-digest", *expected]


def test_explain_without_job_fails_with_usage(repo: Repo) -> None:
    result = repo.run("explain")

    assert result.returncode != 0
    assert "JOB=" in result.stderr
    assert repo.calls() == []


@pytest.mark.parametrize("old", ["run", "dry-run", "review"])
def test_old_names_are_gone(repo: Repo, old: str) -> None:
    assert repo.run(old).returncode != 0


def test_test_fast_ignores_exported_postgres_url(repo: Repo) -> None:
    repo.stub("uv", 'echo "url=${JOB_DIGEST_TEST_POSTGRES_URL-unset}"')

    result = repo.run("test-fast", env={"JOB_DIGEST_TEST_POSTGRES_URL": "x"})

    assert "url=unset" in result.stdout


def test_setup_keeps_extra_packages_and_installs_hooks(repo: Repo) -> None:
    assert repo.run("setup").returncode == 0

    assert repo.calls() == [
        ["uv", "sync", "--inexact"],
        ["uv", "run", "pre-commit", "install"],
    ]


def test_test_db_starts_a_local_only_container(repo: Repo) -> None:
    repo.stub("docker", 'case "$1" in inspect) exit 1;; esac')

    assert repo.run("test-db").returncode == 0

    started = next(call for call in repo.calls() if call[1] == "run")
    assert "127.0.0.1:55432:5432" in started


@pytest.mark.parametrize(
    "value",
    ["a`touch pwned`", "a$(shell touch pwned)", 'x" ; touch pwned ; "', "p=$100"],
)
@pytest.mark.parametrize(
    ("target", "name", "before"),
    [
        ("explain", "JOB", ["explain"]),
        ("feedback", "PROFILE", ["feedback", "--profile"]),
        ("funnel", "RUNS", ["funnel", "--runs"]),
        ("tracker", "PORT", ["tracker", "--port"]),
        ("dupes", "DAYS", ["dupes", "--days"]),
    ],
)
def test_argument_values_are_never_executed(
    repo: Repo, target: str, name: str, before: list[str], value: str
) -> None:
    repo.run(target, f"{name}={value}")

    assert not (repo.root / "pwned").exists()
    assert repo.calls() == [["uv", "run", "job-digest", *before, value]]


HOSTILE = ["a`touch pwned`", "a$(shell touch pwned)", 'x" ; touch pwned ; "', "p$ss"]
DEFAULT_URL = "postgresql+psycopg://jobdigest:jobdigest@localhost:{}/jobdigest_test"


def record_url(repo: Repo) -> None:
    repo.stub("uv", 'printf %s "$JOB_DIGEST_TEST_POSTGRES_URL" > url')


@pytest.mark.parametrize("value", HOSTILE)
@pytest.mark.parametrize("from_env", [True, False])
def test_postgres_url_reaches_tests_unchanged(
    repo: Repo, value: str, from_env: bool
) -> None:
    record_url(repo)
    name = "JOB_DIGEST_TEST_POSTGRES_URL"

    if from_env:
        repo.run("test", env={name: value})
    else:
        repo.run("test", f"{name}={value}")

    assert not (repo.root / "pwned").exists()
    assert (repo.root / "url").read_text() == value


@pytest.mark.parametrize(
    ("args", "port"), [([], "55432"), (["TEST_DB_PORT=6000"], "6000")]
)
def test_default_postgres_url_follows_the_port(
    repo: Repo, args: list[str], port: str
) -> None:
    record_url(repo)

    assert repo.run("test", *args).returncode == 0

    assert (repo.root / "url").read_text() == DEFAULT_URL.format(port)


@pytest.mark.parametrize("value", HOSTILE[:3])
@pytest.mark.parametrize("target", ["test", "test-db"])
def test_database_port_is_never_executed(repo: Repo, target: str, value: str) -> None:
    repo.run(target, f"TEST_DB_PORT={value}")

    assert not (repo.root / "pwned").exists()
