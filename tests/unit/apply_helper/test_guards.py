from __future__ import annotations

import random

import pytest

from job_digest.apply_helper.guards import (
    GuardError,
    check_final_url,
    check_robots,
    host_allowed,
    jitter_seconds,
    refuse_in_actions,
)

ALLOWED = frozenset({"greenhouse.io"})
UA = "job-digest-test"


def test_exact_and_subdomain_allowed() -> None:
    assert host_allowed("https://greenhouse.io/apply/1", ALLOWED)
    assert host_allowed("https://boards.greenhouse.io/acme/jobs/1", ALLOWED)


def test_lookalike_hosts_rejected() -> None:
    assert not host_allowed("https://evilgreenhouse.io/x", ALLOWED)
    assert not host_allowed("https://greenhouse.io.evil.com/x", ALLOWED)


def test_himalayas_denied_even_if_allowlisted() -> None:
    both = frozenset({"himalayas.app", "greenhouse.io"})
    assert not host_allowed("https://himalayas.app/jobs/x", both)
    assert not host_allowed("https://www.himalayas.app/jobs/x/apply", both)


def test_non_http_and_empty_rejected() -> None:
    assert not host_allowed("ftp://boards.greenhouse.io/x", ALLOWED)
    assert not host_allowed("not a url", ALLOWED)
    assert not host_allowed("", ALLOWED)


def test_empty_allowlist_rejects_everything() -> None:
    assert not host_allowed("https://boards.greenhouse.io/x", frozenset())


def test_robots_unreachable_fails_closed() -> None:
    with pytest.raises(GuardError):
        check_robots("https://boards.greenhouse.io/x", lambda _origin: None, UA)


def test_robots_fetch_error_fails_closed() -> None:
    def boom(_origin: str) -> str | None:
        raise RuntimeError("network down")

    with pytest.raises(GuardError):
        check_robots("https://boards.greenhouse.io/x", boom, UA)


def test_robots_disallow_blocks() -> None:
    robots = "User-agent: *\nDisallow: /apply\n"
    with pytest.raises(GuardError):
        check_robots("https://boards.greenhouse.io/apply/1", lambda _o: robots, UA)


def test_robots_allow_passes() -> None:
    robots = "User-agent: *\nDisallow: /private\n"
    check_robots("https://boards.greenhouse.io/acme/jobs/1", lambda _o: robots, UA)


def test_actions_refused() -> None:
    with pytest.raises(GuardError):
        refuse_in_actions({"GITHUB_ACTIONS": "true"})
    refuse_in_actions({})
    refuse_in_actions({"GITHUB_ACTIONS": "false"})


def test_jitter_in_range() -> None:
    rng = random.Random(0)
    draws = [jitter_seconds(rng) for _ in range(1000)]
    assert all(2.0 <= value <= 5.0 for value in draws)


def test_redirect_off_allowlist_rejected() -> None:
    check_final_url("https://boards.greenhouse.io/acme/jobs/1", ALLOWED)
    with pytest.raises(GuardError):
        check_final_url("https://other.example.com/jobs/1", ALLOWED)
    with pytest.raises(GuardError):
        check_final_url("https://himalayas.app/jobs/1", ALLOWED)
