"""Turn form questions into the rows the review page shows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from job_digest.wingman.answers import AnswersFile
from job_digest.wingman.fill.options import pick_option
from job_digest.wingman.matcher import (
    answer_for,
    match_question,
    question_key,
    top_candidates,
)
from job_digest.wingman.questions import CollectedQuestion


@dataclass(frozen=True)
class Row:
    question: str
    required: bool
    options: tuple[str, ...]
    picked_option: str | None
    entry_id: str | None
    wording: str | None
    score: float
    unsure: bool
    exact: bool
    answer: str
    from_profile: bool


def build_rows(
    questions: Sequence[CollectedQuestion],
    answers: AnswersFile,
    profile: str | None,
) -> list[Row]:
    entries = {entry.id: entry for entry in answers.entries}
    rows: list[Row] = []
    for question in questions:
        outcome = match_question(question.label, answers, profile).outcome
        candidates = top_candidates(question.label, answers, n=1).candidates
        # With no shared word any "closest" entry would be an arbitrary one.
        closest = candidates[0] if candidates and candidates[0].score > 0 else None
        answer = answer_for(entries[closest.entry_id], profile) if closest else ""
        picked = pick_option(answer, question.options).label if answer else None
        rows.append(
            Row(
                question=question.label,
                required=question.required,
                options=tuple(question.options),
                picked_option=picked,
                entry_id=closest.entry_id if closest else None,
                wording=closest.wording if closest else None,
                score=closest.score if closest else 0.0,
                unsure=outcome != "match",
                exact=closest is not None
                and question_key(closest.wording) == question_key(question.label),
                answer=answer,
                from_profile=closest is not None
                and profile in entries[closest.entry_id].profiles,
            )
        )
    return rows


def profile_ids(answers: AnswersFile) -> list[str]:
    return sorted({key for entry in answers.entries for key in entry.profiles})
