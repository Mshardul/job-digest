from __future__ import annotations

from pathlib import Path

import yaml

from job_digest.wingman.answers import AnswersFile
from job_digest.wingman.matcher import (
    match_question,
    normalize_tokens,
    record_unmatched,
    top_candidates,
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


def test_choice_entry_matches_like_any_other() -> None:
    same = "Do you now or will you in the future require visa sponsorship to work here?"
    result = match_question(same, _bank(SPONSOR))
    assert result.outcome == "match"
    assert result.answer == "No."


def test_flipped_wording_matches_when_score_is_high() -> None:
    # Accepted trade-off: the owner reviews every answer before submitting.
    flipped = (
        "Do you now or will you in the future not require visa sponsorship "
        "to work here?"
    )
    result = match_question(flipped, _bank(SPONSOR))
    assert result.score >= 0.8
    assert result.outcome == "match"
    assert result.answer == "No."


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


def test_top_candidates_returns_three_in_order_and_gap() -> None:
    entries = (
        {
            "id": "exact",
            "question": "What is your notice period?",
            "kind": "fact",
            "answer": "30 days.",
        },
        {
            "id": "partial",
            "question": "Notice period details",
            "kind": "fact",
            "answer": "30 days.",
        },
        {
            "id": "weak",
            "question": "Notice email preference",
            "kind": "fact",
            "answer": "Email.",
        },
        {
            "id": "unrelated",
            "question": "Describe a time you led a team",
            "kind": "narrative",
            "answer": "Led a team.",
        },
    )
    bank = _bank(*entries)
    question = "What is your notice period?"
    trace = top_candidates(question, bank)
    assert len(trace.candidates) == 3
    assert [c.entry_id for c in trace.candidates] == ["exact", "partial", "weak"]
    assert trace.candidates[0].score >= trace.candidates[1].score
    assert trace.candidates[1].score >= trace.candidates[2].score
    assert trace.gap == trace.candidates[0].score - trace.candidates[1].score
    best = match_question(question, bank)
    assert trace.candidates[0].score == best.score
    assert trace.candidates[0].wording == best.matched_wording


def test_top_candidates_with_fewer_than_three_and_single_entry() -> None:
    two = _bank(NOTICE, SPONSOR)
    trace_two = top_candidates("What is your notice period?", two)
    assert len(trace_two.candidates) == 2
    assert (
        trace_two.gap == trace_two.candidates[0].score - trace_two.candidates[1].score
    )

    one = _bank(NOTICE)
    trace_one = top_candidates("What is your notice period?", one)
    assert len(trace_one.candidates) == 1
    assert trace_one.gap == trace_one.candidates[0].score


def test_top_candidates_empty_bank_gives_no_candidates_and_zero_gap() -> None:
    trace = top_candidates("Anything", _bank())
    assert trace.candidates == ()
    assert trace.gap == 0.0
