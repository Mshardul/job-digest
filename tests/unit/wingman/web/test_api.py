from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from job_digest.wingman.web.api import WingmanApi
from job_digest.wingman.web.inputs import InputError, detect_kind, read_input

ANSWERS = """\
entries:
  - id: notice-period
    question: What is your notice period?
    kind: fact
    answer: 30 days.
"""


@pytest.fixture
def app(tmp_path: Path) -> WingmanApi:
    answers = tmp_path / "answers.yaml"
    answers.write_text(ANSWERS, encoding="utf-8")
    return WingmanApi(answers_path=answers, read=read_input)


def call(
    app: WingmanApi, method: str, path: str, body: object = None
) -> tuple[int, Any]:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    status, _, payload = app.api(method, path, raw)
    return status, json.loads(payload)


def review(app: WingmanApi, text: str) -> tuple[int, Any]:
    return call(app, "POST", "/api/review", {"input": text, "profile": None})


def pairs(app: WingmanApi) -> Any:
    return call(app, "GET", "/api/pairs")[1]["pairs"]


def save(app: WingmanApi, change: dict[str, Any], write: bool = True) -> Any:
    return call(app, "POST", "/api/save", {"changes": [change], "write": write})


def test_review_keeps_every_line(app: WingmanApi) -> None:
    status, data = review(app, "When is notice?\n\nWhen is notice?\n")
    assert status == 200
    assert len(data["rows"]) == 2


def test_blank_input_says_so(app: WingmanApi) -> None:
    status, data = review(app, "  \n ")
    assert (status, data["rows"]) == (200, [])
    assert "No questions found" in data["notes"]


def test_broken_answers_file_names_entry_only(app: WingmanApi) -> None:
    app.answers_path.write_text(
        ANSWERS.replace("kind: fact", "kind: secretkind"), encoding="utf-8"
    )
    status, data = review(app, "What is your notice period?")
    assert status == 422
    assert "notice-period" in data["error"]
    assert "30 days" not in data["error"]


def test_bad_requests(app: WingmanApi) -> None:
    assert call(app, "POST", "/api/review", b"{nope")[0] == 400
    assert call(app, "POST", "/api/decide", {"questions": "one"})[0] == 400
    assert call(app, "GET", "/nothing")[0] == 404


def test_entries_listed_for_the_picker(app: WingmanApi) -> None:
    assert call(app, "GET", "/api/entries")[1] == {
        "entries": [{"id": "notice-period", "question": "What is your notice period?"}],
        "profiles": [],
    }


def test_input_kinds() -> None:
    assert detect_kind("https://boards.greenhouse.io/acme/jobs/1") == "url"
    assert detect_kind("  <form></form>") == "html"
    assert detect_kind("What is your name?\nhttps://example.test") == "text"
    with pytest.raises(InputError, match="not supported yet"):
        read_input("https://example.test/x")


def test_unreadable_answers_file_is_an_error_not_a_dropped_connection(
    app: WingmanApi,
) -> None:
    app.answers_path.write_bytes(b"\xff\xfe")

    status, data = review(app, "What is your notice period?")

    assert status == 500
    assert "UnicodeDecodeError" in data["error"]


def test_review_records_close_and_new_questions(app: WingmanApi) -> None:
    review(
        app,
        "Notice period details\nDescribe a team you led\nWhat is your notice period?",
    )
    assert [(i["question"], i["kind"]) for i in pairs(app)] == [
        ("Notice period details", "match"),
        ("Describe a team you led", "new"),
    ]


def test_an_undecided_question_that_now_matches_is_dropped(app: WingmanApi) -> None:
    review(app, "Describe a team you led")
    app.answers_path.write_text(
        ANSWERS
        + "  - id: team\n    question: Describe a team you led\n"
        + "    kind: narrative\n    answer: Yes.\n",
        encoding="utf-8",
    )
    assert pairs(app) == []


def test_decide_rejects_returns_and_converts(app: WingmanApi) -> None:
    review(app, "Notice period details")
    body = {"questions": ["Notice period details"], "state": "rejected"}
    assert call(app, "POST", "/api/decide", body)[0] == 200
    assert pairs(app)[0]["state"] == "rejected"
    call(app, "POST", "/api/decide", body | {"state": "undecided", "kind": "new"})
    assert (pairs(app)[0]["state"], pairs(app)[0]["kind"]) == ("undecided", "new")


def test_preview_then_approve_a_match(app: WingmanApi) -> None:
    review(app, "Notice period details")
    change = {
        "type": "variant",
        "question": "Notice period details",
        "entry_id": "notice-period",
    }
    status, data = save(app, change, write=False)
    assert (status, pairs(app)[0]["state"]) == (200, "undecided")
    assert "Notice period details" in data["preview"]
    assert app.answers_path.read_text("utf-8") == ANSWERS

    status, data = save(app, change)
    assert status == 200
    assert data["pairs"][0]["state"] == "approved"
    assert "Notice period details" in app.answers_path.read_text("utf-8")


def test_save_an_answer_and_remember_the_wording(app: WingmanApi) -> None:
    change = {
        "type": "answer",
        "question": "Notice details",
        "entry_id": "notice-period",
        "answer": "Two weeks.",
        "profile": None,
        "remember": True,
    }
    assert save(app, change)[0] == 200
    text = app.answers_path.read_text("utf-8")
    assert "answer: Two weeks." in text and "Notice details" in text
    assert pairs(app)[0]["state"] == "approved"


def test_save_a_new_entry(app: WingmanApi) -> None:
    review(app, "Describe a team you led")
    fields = {
        "id": "team",
        "question": "Describe a team you led",
        "kind": "narrative",
        "answer": "Five people.",
    }
    change = {"type": "entry", "question": "Describe a team you led", "fields": fields}
    assert save(app, change)[0] == 200
    assert "id: team" in app.answers_path.read_text("utf-8")
    [item] = pairs(app)
    assert (item["state"], item["entry"], item["kind"]) == ("approved", "team", "new")


@pytest.mark.parametrize(
    "change",
    [
        {"type": "nope"},
        {"type": "variant", "question": 1, "entry_id": "notice-period"},
        {"type": "answer", "entry_id": "notice-period", "answer": 2},
        {"type": "entry", "question": "Q", "fields": "text"},
        {
            "type": "entry",
            "question": "Q",
            "fields": {
                "id": "a",
                "question": "Q",
                "kind": "fact",
                "answer": "x",
                "profiles": ["secret"],
            },
        },
    ],
)
def test_a_bad_save_writes_nothing(app: WingmanApi, change: dict[str, Any]) -> None:
    status, data = save(app, change)
    assert status in (400, 422)
    assert "secret" not in data["error"]
    assert app.answers_path.read_text("utf-8") == ANSWERS


def test_a_solved_question_from_the_command_line_stays_gone(app: WingmanApi) -> None:
    question = app.answers_path.read_text("utf-8").split("question: ")[1]
    question = question.split("\n")[0].strip("\"'")
    (app.answers_path.parent / "unmatched.yaml").write_text(
        yaml.safe_dump({"unmatched": [{"question": question, "score": 0.1}]}),
        encoding="utf-8",
    )
    assert pairs(app) == []
    assert pairs(app) == []


def test_a_bad_review_list_neither_hides_answers_nor_undoes_a_save(
    app: WingmanApi,
) -> None:
    folder = app.answers_path.parent / "review"
    folder.mkdir()
    (folder / "questions.yaml").write_text("- [broken", encoding="utf-8")

    status, body = review(app, "Something never asked before")
    assert status == 200
    assert any("questions.yaml" in note for note in body["notes"])

    fields = {"id": "fresh", "question": "Fresh?", "kind": "fact", "answer": "Yes"}
    change = {"type": "entry", "question": "Fresh?", "fields": fields}
    saved = save(app, change)[1]
    assert "questions.yaml" in saved["warning"]
    assert "fresh" in [e["id"] for e in saved["entries"]]
