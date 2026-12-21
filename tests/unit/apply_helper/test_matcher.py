from __future__ import annotations

from pathlib import Path

import yaml

from job_digest.apply_helper.answers import AnswersFile
from job_digest.apply_helper.matcher import (
    match_question,
    normalize_tokens,
    record_unmatched,
)


def _bank(*entries: dict[str, object]) -> AnswersFile:
    return AnswersFile.model_validate({"entries": list(entries)})


NOTICE = {
    "id": "notice-period",
    "question": "What is your notice period?",
    "variants": ["When can you start?", "How soon can you join?"],
    "kind": "fact",
    "answer": "30 days.",
}
SPONSOR = {
    "id": "sponsorship",
    "question": (
        "Do you now or will you in the future require visa sponsorship to work here?"
    ),
    "kind": "choice",
    "answer": "No.",
}
PORTFOLIO = {
    "id": "portfolio",
    "question": "Link to your portfolio",
    "kind": "fact",
    "answer": "https://example.com/me",
    "profiles": {"platform": "https://example.com/platform"},
}


def test_normalize_drops_punctuation_case_and_filler() -> None:
    assert normalize_tokens("Please, what is YOUR notice period?") == frozenset(
        {"notice", "period"}
    )


def test_exact_question_matches() -> None:
    result = match_question("What is your notice period?", _bank(NOTICE))
    assert result.outcome == "match"
    assert result.score == 1.0
    assert result.answer == "30 days."
    assert result.entry_id == "notice-period"
    assert result.matched_wording == "What is your notice period?"


def test_variant_matches_despite_case_and_punctuation() -> None:
    result = match_question("when can you start", _bank(NOTICE))
    assert result.outcome == "match"
    assert result.matched_wording == "When can you start?"
    assert result.answer == "30 days."


def test_partial_overlap_is_unsure_and_hides_the_answer() -> None:
    result = match_question("Notice period details", _bank(NOTICE))
    assert result.outcome == "unsure"
    assert result.answer is None
    assert result.entry_id == "notice-period"
    assert 0.5 <= result.score < 0.8


def test_unrelated_question_is_no_match() -> None:
    result = match_question("Describe a time you led a team", _bank(NOTICE))
    assert result.outcome == "no_match"
    assert result.answer is None


def test_empty_bank_is_no_match() -> None:
    result = match_question("Anything at all", _bank())
    assert result.outcome == "no_match"
    assert result.entry_id is None


def test_choice_guard_downgrades_a_flipped_question() -> None:
    flipped = (
        "Do you now or will you in the future not require visa sponsorship "
        "to work here?"
    )
    result = match_question(flipped, _bank(SPONSOR))
    assert result.score >= 0.8
    assert result.outcome == "unsure"
    assert result.answer is None


def test_choice_without_flip_still_matches() -> None:
    same = "Do you now or will you in the future require visa sponsorship to work here?"
    result = match_question(same, _bank(SPONSOR))
    assert result.outcome == "match"
    assert result.answer == "No."


def test_guard_applies_to_choice_entries_only() -> None:
    fact = {
        "id": "links",
        "question": (
            "Share a link to your public portfolio or code samples website repository"
        ),
        "kind": "fact",
        "answer": "https://example.com/me",
    }
    result = match_question(
        "Share a link to your public portfolio or code samples website repository not",
        _bank(fact),
    )
    assert result.outcome == "match"


def test_tie_between_entries_with_different_answers_is_unsure() -> None:
    city = {
        "id": "city",
        "question": "Where are you located?",
        "kind": "fact",
        "answer": "Berlin",
    }
    country = {
        "id": "country",
        "question": "Where are you located?",
        "kind": "fact",
        "answer": "Germany",
    }
    assert (
        match_question("Where are you located", _bank(city, country)).outcome
        == "unsure"
    )


def test_tie_with_the_same_answer_still_matches() -> None:
    first = {
        "id": "a",
        "question": "Where are you located?",
        "kind": "fact",
        "answer": "Berlin",
    }
    second = {
        "id": "b",
        "question": "Where are you located?",
        "kind": "fact",
        "answer": "Berlin",
    }
    assert (
        match_question("Where are you located", _bank(first, second)).outcome == "match"
    )


def test_profile_override_replaces_the_default_answer() -> None:
    default = match_question("Link to your portfolio", _bank(PORTFOLIO))
    platform = match_question(
        "Link to your portfolio", _bank(PORTFOLIO), profile="platform"
    )
    assert default.answer == "https://example.com/me"
    assert platform.answer == "https://example.com/platform"


def test_record_unmatched_skips_matches_dedupes_and_never_stores_answers(
    tmp_path: Path,
) -> None:
    bank = _bank(NOTICE)
    results = [
        match_question("What is your notice period?", bank),
        match_question("Notice period details", bank),
        match_question("Describe a time you led a team", bank),
    ]
    path = tmp_path / "unmatched.yaml"
    assert record_unmatched(path, results) == 2
    again = [match_question("describe a TIME you led a team!", bank)]
    assert record_unmatched(path, again) == 0
    text = path.read_text(encoding="utf-8")
    assert "30 days." not in text
    data = yaml.safe_load(text)
    assert [item["question"] for item in data["unmatched"]] == [
        "Notice period details",
        "Describe a time you led a team",
    ]
    assert data["unmatched"][0]["closest"] == "notice-period"
    assert data["unmatched"][1]["closest"] is None
