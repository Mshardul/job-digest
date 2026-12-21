from __future__ import annotations

import logging
import random
from pathlib import Path

import httpx
import pytest

from job_digest.apply_helper import collector
from job_digest.apply_helper.collector import collect_questions
from job_digest.apply_helper.guards import GuardError
from job_digest.apply_helper.questions import CollectedQuestion

ALLOWED = frozenset({"forms.example.com"})
URL = "https://forms.example.com/jobs/1"
ROBOTS_OK = "User-agent: *\nDisallow: /private\n"


class FakeAdapter:
    name = "example"
    host = "forms.example.com"

    def parse(self, html: str) -> list[CollectedQuestion]:
        return [
            CollectedQuestion(
                label="Secret Label Text", field_type="text", required=True
            )
        ]


@pytest.fixture(autouse=True)
def _adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(collector.ADAPTERS, "example", FakeAdapter())


def _run(tmp_path: Path, calls: list[str], **overrides: object) -> int:
    def fetch_html(url: str) -> tuple[str, str]:
        calls.append("fetch")
        return url, "<html></html>"

    def fetch_robots(_origin: str) -> str | None:
        calls.append("robots")
        return ROBOTS_OK

    def sleep(_seconds: float) -> None:
        calls.append("sleep")

    kwargs: dict[str, object] = {
        "fetch_html": fetch_html,
        "fetch_robots": fetch_robots,
        "env": {},
        "out_dir": tmp_path / "questions",
        "sleep": sleep,
        "rng": random.Random(0),
        "allowed": ALLOWED,
    }
    kwargs.update(overrides)
    return collect_questions("example", URL, **kwargs)  # type: ignore[arg-type]


def test_runs_guards_in_order(tmp_path: Path) -> None:
    calls: list[str] = []
    assert _run(tmp_path, calls) == 1
    assert calls == ["robots", "sleep", "fetch"]
    assert (tmp_path / "questions" / "example.yaml").exists()


def test_actions_refusal_before_any_fetch(tmp_path: Path) -> None:
    calls: list[str] = []
    with pytest.raises(GuardError):
        _run(tmp_path, calls, env={"GITHUB_ACTIONS": "true"})
    assert calls == []


def test_redirect_off_allowlist_writes_nothing(tmp_path: Path) -> None:
    calls: list[str] = []

    def redirected(_url: str) -> tuple[str, str]:
        calls.append("fetch")
        return "https://elsewhere.example.org/x", "<html></html>"

    with pytest.raises(GuardError):
        _run(tmp_path, calls, fetch_html=redirected)
    assert not (tmp_path / "questions").exists()


def test_robots_failure_writes_nothing(tmp_path: Path) -> None:
    calls: list[str] = []
    with pytest.raises(GuardError):
        _run(tmp_path, calls, fetch_robots=lambda _origin: None)
    assert "fetch" not in calls
    assert not (tmp_path / "questions").exists()


def test_host_not_allowlisted_refused_before_robots(tmp_path: Path) -> None:
    calls: list[str] = []
    with pytest.raises(GuardError):
        _run(tmp_path, calls, allowed=frozenset())
    assert calls == []


def test_unknown_source_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown source"):
        collect_questions(
            "nope",
            URL,
            fetch_html=lambda u: (u, ""),
            fetch_robots=lambda _o: ROBOTS_OK,
            env={},
            out_dir=tmp_path,
            sleep=lambda _s: None,
            rng=random.Random(0),
            allowed=ALLOWED,
        )


def test_logs_count_only(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    _run(tmp_path, [])
    assert "Secret Label Text" not in caplog.text
    assert URL not in caplog.text


def _robots_response(final_url: str, status: int = 200) -> httpx.Response:
    request = httpx.Request("GET", final_url)
    return httpx.Response(status, text=ROBOTS_OK, request=request)


def test_robots_redirect_to_other_host_is_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: _robots_response("https://other.example.org/robots.txt"),
    )
    assert collector.default_fetch_robots("https://forms.example.com") is None


def test_robots_non_200_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: _robots_response("https://forms.example.com/robots.txt", 503),
    )
    assert collector.default_fetch_robots("https://forms.example.com") is None


def test_robots_same_host_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: _robots_response("https://forms.example.com/robots.txt"),
    )
    assert collector.default_fetch_robots("https://forms.example.com") == ROBOTS_OK
