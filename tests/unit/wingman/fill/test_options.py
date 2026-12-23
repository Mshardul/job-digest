from __future__ import annotations

from job_digest.wingman.fill.options import pick_option


def test_yes_among_yes_and_no() -> None:
    result = pick_option("Yes", ["Yes", "No"])
    assert result.outcome == "match"
    assert result.label == "Yes"


def test_country_dropdown_matches_single_country() -> None:
    result = pick_option("Germany", ["France", "Germany", "Spain", "United Kingdom"])
    assert result.outcome == "match"
    assert result.label == "Germany"


def test_equal_labels_tie_and_return_unsure() -> None:
    result = pick_option("Yes", ["Yes", "Yes", "No"])
    assert result.outcome == "unsure"
    assert result.label is None


def test_nothing_close_returns_unsure() -> None:
    result = pick_option("Maybe", ["Yes", "No"])
    assert result.outcome == "unsure"
    assert result.label is None


def test_empty_labels_returns_unsure() -> None:
    result = pick_option("Yes", [])
    assert result.outcome == "unsure"
    assert result.label is None


def test_negated_label_scores_like_original() -> None:
    # Accepted trade-off: the owner reviews every form before submitting.
    stored = "I require visa sponsorship to work here"
    negated = "I do not require visa sponsorship to work here"
    result = pick_option(stored, [negated, "Something completely different"])
    assert result.outcome == "match"
    assert result.label == negated
