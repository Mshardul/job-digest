from __future__ import annotations

import pytest

from job_digest.local_server import Response, authorize

GOOD_HOST = {"Host": "127.0.0.1:8765"}


def check(
    method: str,
    path: str,
    headers: dict[str, str],
    token_header: str = "X-Wingman-Token",
) -> Response | None:
    return authorize(
        method, path, headers, port=8765, token="tok", token_header=token_header
    )


def status(response: Response | None) -> int | None:
    return None if response is None else response[0]


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765"])
def test_allows_loopback_hosts(host: str) -> None:
    assert check("GET", "/?token=tok", {"Host": host}) is None


@pytest.mark.parametrize("host", ["evil.test", "127.0.0.1:1", ""])
def test_refuses_other_hosts(host: str) -> None:
    assert status(check("GET", "/?token=tok", {"Host": host})) == 403


def test_refuses_missing_or_wrong_token() -> None:
    assert status(check("GET", "/", GOOD_HOST)) == 403
    assert status(check("GET", "/?token=no", GOOD_HOST)) == 403
    wrong = {**GOOD_HOST, "X-Wingman-Token": "no"}
    assert status(check("GET", "/api/x", wrong)) == 403


def test_query_token_works_only_for_the_page() -> None:
    assert status(check("GET", "/api/x?token=tok", GOOD_HOST)) == 403
    assert status(check("POST", "/?token=tok", GOOD_HOST)) == 403


def test_token_header_name_is_chosen_by_the_page() -> None:
    headers = {**GOOD_HOST, "X-Tracker-Token": "tok"}
    assert check("GET", "/api/x", headers, "X-Tracker-Token") is None
    assert status(check("GET", "/api/x", headers)) == 403
