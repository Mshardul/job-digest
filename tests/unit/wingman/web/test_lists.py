from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from job_digest.wingman.answers import AnswersError
from job_digest.wingman.web.lists import QuestionStore


def _store(tmp_path: Path) -> QuestionStore:
    return QuestionStore(tmp_path / "review", tmp_path / "unmatched.yaml")


def _dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(value), encoding="utf-8")


def test_a_close_match_and_a_new_question_are_told_apart(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.record("  Notice details ", "notice-period", 0.6666, "answer form")
    store.record("Describe a team", "notice-period", 0.2, "answer form")
    store.record("Favourite bug", None, 0.0, "answer form")
    items = store.read()
    assert items[0] == {
        "question": "Notice details",
        "entry": "notice-period",
        "score": 0.67,
        "state": "undecided",
        "kind": "match",
        "seen_on": "answer form",
    }
    assert [item["kind"] for item in items] == ["match", "new", "new"]


def test_a_question_is_kept_once_and_keeps_its_state(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.record("Notice details", "notice-period", 0.67, "answer form")
    store.change(["Notice details"], state="rejected")
    store.record("Your notice details?", "notice-period", 0.67, "answer form")
    [item] = store.read()
    assert item["state"] == "rejected"


def test_the_old_lists_are_carried_over_once(tmp_path: Path) -> None:
    _dump(
        tmp_path / "review" / "accepted.yaml",
        [{"question": "How soon?", "entry": "notice-period", "score": 0.6}],
    )
    _dump(
        tmp_path / "review" / "rejected.yaml",
        [
            {"question": "Pay details", "entry": "salary", "score": 0.0},
            {"question": "Lead a team", "entry": None, "score": 0.0},
        ],
    )
    store = _store(tmp_path)
    found = {i["question"]: (i["kind"], i["state"]) for i in store.read()}
    assert found == {
        "How soon?": ("match", "undecided"),
        "Pay details": ("match", "rejected"),
        "Lead a team": ("new", "undecided"),
    }
    assert (tmp_path / "review" / "accepted.yaml").exists()
    store.change(["How soon?"], state="approved")
    # The old lists are not read again, so the decision stays.
    assert [i["state"] for i in store.read()] == ["approved", "rejected", "undecided"]


def test_command_line_questions_join_without_repeats(tmp_path: Path) -> None:
    _dump(
        tmp_path / "unmatched.yaml",
        {
            "unmatched": [
                {"question": "Time zones?", "closest": "salary", "score": 0.4},
                {"question": "Notice details", "closest": "notice", "score": 0.6},
            ]
        },
    )
    store = _store(tmp_path)
    assert [(i["kind"], i["seen_on"]) for i in store.read()] == [
        ("new", "command line"),
        ("match", "command line"),
    ]
    store.change(["Time zones?"], state="rejected")
    assert [i["state"] for i in store.read()] == ["rejected", "undecided"]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("review/questions.yaml", "- [broken"),
        ("review/questions.yaml", "- entry: a\n"),
        ("review/questions.yaml", "a: 1\n"),
        ("review/accepted.yaml", "- entry: a\n"),
        ("review/rejected.yaml", "- question: 5\n"),
        ("unmatched.yaml", "unmatched:\n- question: Q\n  score: null\n"),
    ],
)
def test_a_bad_list_is_named_and_left_alone(
    tmp_path: Path, name: str, content: str
) -> None:
    bad = tmp_path / name
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text(content, encoding="utf-8")
    with pytest.raises(AnswersError, match=bad.name):
        _store(tmp_path).read()
    assert bad.read_text("utf-8") == content


def test_an_empty_unmatched_list_is_fine(tmp_path: Path) -> None:
    (tmp_path / "unmatched.yaml").write_text("unmatched:\n", encoding="utf-8")
    assert _store(tmp_path).read() == []
