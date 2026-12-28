from __future__ import annotations

from job_digest.wingman.answers import AnswersFile
from job_digest.wingman.questions import CollectedQuestion
from job_digest.wingman.web.review import Row, build_rows, profile_ids

ANSWERS = AnswersFile.model_validate(
    {
        "entries": [
            {
                "id": "notice-period",
                "question": "What is your notice period?",
                "kind": "fact",
                "answer": "30 days.",
            },
            {
                "id": "sponsorship",
                "question": "Do you require visa sponsorship?",
                "kind": "choice",
                "answer": "No",
                "profiles": {"web": "Yes", "platform": "Yes"},
            },
        ]
    }
)


def _row(label: str, profile: str | None = None, **extra: object) -> Row:
    question = CollectedQuestion.model_validate(
        {"label": label, "field_type": "text", "required": False, **extra}
    )
    return build_rows([question], ANSWERS, profile)[0]


def test_match_shows_answer() -> None:
    row = _row("What is your notice period?")
    assert (row.unsure, row.exact, row.answer) == (False, True, "30 days.")


def test_low_score_still_shows_closest_answer() -> None:
    row = _row("Notice period details")
    assert row.unsure is True
    assert row.exact is False
    assert row.entry_id == "notice-period"
    assert row.answer == "30 days."


def test_no_shared_words_shows_nothing() -> None:
    row = _row("Describe a team you led")
    assert (row.score, row.entry_id, row.wording, row.answer) == (0.0, None, None, "")
    assert row.unsure is True


def test_profile_override_used() -> None:
    assert _row("Do you require visa sponsorship?", "web").answer == "Yes"


def test_row_says_when_the_answer_is_a_profile_override() -> None:
    assert _row("Do you require visa sponsorship?", "web").from_profile is True
    assert _row("Do you require visa sponsorship?").from_profile is False
    assert _row("What is your notice period?", "web").from_profile is False


def test_option_picked_from_answer() -> None:
    row = _row("Do you require visa sponsorship?", options=["Yes", "No"])
    assert row.picked_option == "No"
    assert row.options == ("Yes", "No")


def test_profile_ids_sorted() -> None:
    assert profile_ids(ANSWERS) == ["platform", "web"]
