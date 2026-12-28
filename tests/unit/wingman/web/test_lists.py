from __future__ import annotations

from pathlib import Path

from job_digest.wingman.web.lists import FeedbackStore


def _store(tmp_path: Path) -> FeedbackStore:
    return FeedbackStore(tmp_path / "private" / "review")


def test_accept_writes_question_entry_and_score_only(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.accept("  Notice period details ", "notice-period", 0.6666)
    assert store.read() == {
        "accepted": [
            {
                "question": "Notice period details",
                "entry": "notice-period",
                "score": 0.67,
            }
        ],
        "rejected": [],
    }
    assert (tmp_path / "private" / "review" / "accepted.yaml").exists()


def test_repeat_is_kept_once(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.accept("Notice period details", "notice-period", 0.67)
    store.accept("Your notice period, details?", "notice-period", 0.67)
    assert len(store.read()["accepted"]) == 1


def test_a_question_is_in_one_list_only(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.reject("Notice period details", "notice-period", 0.67)
    store.accept("Notice period details", "notice-period", 0.67)
    assert store.read()["rejected"] == []
    assert len(store.read()["accepted"]) == 1


def test_assign_moves_to_accepted_under_entry(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.reject("Expected salary?", None, 0.0)
    store.assign("Expected salary?", "salary")
    assert store.read()["rejected"] == []
    assert store.read()["accepted"][0]["entry"] == "salary"


def test_move_switches_lists_both_ways(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.accept("Notice period details", "notice-period", 0.67)
    store.move("Notice period details")
    assert len(store.read()["rejected"]) == 1
    store.move("Notice period details")
    assert len(store.read()["accepted"]) == 1
    assert store.read()["rejected"] == []


def test_remove_deletes_from_either_list(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.accept("One thing", "a", 0.6)
    store.reject("Another matter", None, 0.0)
    store.remove("One thing")
    store.remove("Another matter")
    assert store.read() == {"accepted": [], "rejected": []}
