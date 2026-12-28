from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from job_digest.wingman.web.inputs import InputError, detect_kind, read_input
from job_digest.wingman.web.server import PAGE_PATH, App

ANSWERS = """\
entries:
  - id: notice-period
    question: What is your notice period?
    kind: fact
    answer: 30 days.
"""
HOST = "127.0.0.1:8765"


@pytest.fixture
def app(tmp_path: Path) -> App:
    answers = tmp_path / "answers.yaml"
    answers.write_text(ANSWERS, encoding="utf-8")
    return App(answers_path=answers, token="tok", port=8765, read=read_input)


def call(
    app: App,
    method: str,
    path: str,
    body: object = None,
    *,
    host: str = HOST,
    token: str = "tok",
) -> tuple[int, Any]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Host": host, "X-Wingman-Token": token}
    status, content_type, payload = app.handle(method, path, headers, raw)
    if content_type.startswith("application/json"):
        return status, json.loads(payload)
    return status, payload.decode()


def review(app: App, text: str) -> tuple[int, Any]:
    return call(app, "POST", "/api/review", {"input": text, "profile": None})


def lists(app: App) -> Any:
    return call(app, "GET", "/api/lists")[1]


def test_wrong_token_refused(app: App) -> None:
    assert call(app, "GET", "/api/lists", token="nope")[0] == 403
    assert call(app, "GET", "/api/lists", token="")[0] == 403
    assert call(app, "GET", "/?token=nope")[0] == 403


def test_page_needs_the_token_in_the_url(app: App) -> None:
    status, page = call(app, "GET", "/?token=tok", token="")
    assert status == 200
    assert "Wingman" in page


def test_foreign_host_refused(app: App) -> None:
    assert call(app, "GET", "/api/lists", host="evil.example")[0] == 403


def test_localhost_names_accepted(app: App) -> None:
    for host in ("127.0.0.1:8765", "localhost:8765"):
        assert call(app, "GET", "/api/lists", host=host)[0] == 200


def test_review_keeps_every_line(app: App) -> None:
    status, data = review(app, "When is notice?\n\nWhen is notice?\n")
    assert status == 200
    assert len(data["rows"]) == 2


def test_blank_input_says_so(app: App) -> None:
    status, data = review(app, "  \n ")
    assert (status, data["rows"]) == (200, [])
    assert "No questions found" in data["notes"]


def test_broken_answers_file_names_entry_only(app: App) -> None:
    app.answers_path.write_text(
        ANSWERS.replace("kind: fact", "kind: secretkind"), encoding="utf-8"
    )
    status, data = review(app, "What is your notice period?")
    assert status == 422
    assert "notice-period" in data["error"]
    assert "30 days" not in data["error"]


def test_bad_requests(app: App) -> None:
    assert call(app, "POST", "/api/review", b"x" * (5 * 1024 * 1024 + 1))[0] == 413
    assert call(app, "POST", "/api/review", b"{nope")[0] == 400
    assert call(app, "POST", "/api/feedback", {"action": "explode"})[0] == 400
    assert call(app, "GET", "/nothing")[0] == 404


def test_accepting_an_exact_match_writes_nothing(app: App) -> None:
    call(
        app,
        "POST",
        "/api/feedback",
        {
            "action": "accept",
            "question": "What is your notice period?",
            "entry_id": "notice-period",
            "score": 1.0,
        },
    )
    assert lists(app)["accepted"] == []


def test_reject_is_stored(app: App) -> None:
    call(
        app,
        "POST",
        "/api/feedback",
        {
            "action": "reject",
            "question": "Notice details",
            "entry_id": "notice-period",
            "score": 0.5,
        },
    )
    stored = yaml.safe_load(
        (app.answers_path.parent / "review" / "rejected.yaml").read_text()
    )
    assert stored[0]["question"] == "Notice details"


def test_review_lists_unknown_questions_and_drops_solved_ones(app: App) -> None:
    review(app, "Describe a team you led")
    assert [i["question"] for i in lists(app)["rejected"]] == [
        "Describe a team you led"
    ]
    app.answers_path.write_text(
        ANSWERS
        + "  - id: team\n    question: Describe a team you led\n"
        + "    kind: narrative\n    answer: Yes.\n",
        encoding="utf-8",
    )
    review(app, "anything else entirely")
    assert "Describe a team you led" not in [
        i["question"] for i in lists(app)["rejected"]
    ]


def test_entries_listed_for_the_picker(app: App) -> None:
    assert call(app, "GET", "/api/entries")[1] == [
        {"id": "notice-period", "question": "What is your notice period?"}
    ]


def test_input_kinds() -> None:
    assert detect_kind("https://boards.greenhouse.io/acme/jobs/1") == "url"
    assert detect_kind("  <form></form>") == "html"
    assert detect_kind("What is your name?\nhttps://example.test") == "text"
    with pytest.raises(InputError, match="not supported yet"):
        read_input("https://example.test/x")


def test_page_never_uses_inner_html() -> None:
    assert "innerHTML" not in PAGE_PATH.read_text(encoding="utf-8")


def test_unreadable_answers_file_is_an_error_not_a_dropped_connection(
    app: App,
) -> None:
    app.answers_path.write_bytes(b"\xff\xfe")

    status, data = review(app, "What is your notice period?")

    assert status == 500
    assert "UnicodeDecodeError" in data["error"]
