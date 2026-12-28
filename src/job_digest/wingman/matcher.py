"""Match form questions to the answers file with plain text matching.

No model and no network. A wrong confident answer is worse than "I don't know",
so anything doubtful comes back ``unsure`` and prints no answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from job_digest.wingman.answers import AnswerEntry, AnswersFile

MATCH_THRESHOLD = 0.8
UNSURE_THRESHOLD = 0.5

# Filler that does not change what a question asks.
STOP_WORDS: frozenset[str] = frozenset(
    {
        "a", "an", "the", "of", "to", "you", "your", "do", "does", "did", "are",
        "is", "be", "for", "in", "on", "at", "and", "or", "this", "that", "please",
        "with", "will", "can", "would", "our", "we", "us", "it", "as", "what",
        "which", "s",
    }
)  # fmt: skip

Outcome = Literal["match", "unsure", "no_match"]


@dataclass(frozen=True)
class MatchResult:
    question: str
    outcome: Outcome
    score: float
    entry_id: str | None
    matched_wording: str | None
    answer: str | None


@dataclass(frozen=True)
class Candidate:
    entry_id: str
    wording: str
    score: float


@dataclass(frozen=True)
class Trace:
    candidates: tuple[Candidate, ...]
    gap: float


def normalize_tokens(text: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return frozenset(word for word in words if word not in STOP_WORDS)


def _similarity(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def answer_for(entry: AnswerEntry, profile: str | None) -> str:
    if profile is not None and profile in entry.profiles:
        return entry.profiles[profile]
    return entry.answer


def _best_wording(tokens: frozenset[str], entry: AnswerEntry) -> tuple[float, str]:
    best: tuple[float, str] = (-1.0, entry.question)
    for wording in [entry.question, *entry.variants]:
        score = _similarity(tokens, normalize_tokens(wording))
        if score > best[0]:
            best = (score, wording)
    return best


def _score_entries(
    question: str, answers: AnswersFile
) -> list[tuple[tuple[float, str], AnswerEntry]]:
    tokens = normalize_tokens(question)
    return [(_best_wording(tokens, entry), entry) for entry in answers.entries]


def top_candidates(question: str, answers: AnswersFile, n: int = 3) -> Trace:
    if n <= 0:
        return Trace(candidates=(), gap=0.0)
    scored = _score_entries(question, answers)
    if not scored:
        return Trace(candidates=(), gap=0.0)
    scored.sort(key=lambda pair: pair[0][0], reverse=True)
    picked = tuple(
        Candidate(entry_id=entry.id, wording=wording, score=score)
        for (score, wording), entry in scored[:n]
    )
    gap = picked[0].score - picked[1].score if len(picked) >= 2 else picked[0].score
    return Trace(candidates=picked, gap=gap)


def match_question(
    question: str, answers: AnswersFile, profile: str | None = None
) -> MatchResult:
    scored = _score_entries(question, answers)
    if not scored:
        return MatchResult(question, "no_match", 0.0, None, None, None)
    (score, wording), entry = max(scored, key=lambda pair: pair[0][0])
    if score < UNSURE_THRESHOLD:
        return MatchResult(question, "no_match", score, None, None, None)

    outcome: Outcome = "match" if score >= MATCH_THRESHOLD else "unsure"
    if outcome == "match":
        answer = answer_for(entry, profile)
        for (other_score, _), other in scored:
            if other is entry or abs(other_score - score) > 1e-9:
                continue
            if answer_for(other, profile) != answer:
                outcome = "unsure"
                break
    answer_out = answer_for(entry, profile) if outcome == "match" else None
    return MatchResult(question, outcome, score, entry.id, wording, answer_out)


def question_key(question: str) -> str:
    return " ".join(sorted(normalize_tokens(question)))


def record_unmatched(path: Path, results: list[MatchResult]) -> int:
    """Append unsure and no-match questions to ``path``; return how many were new.

    The file holds question wording, the closest entry id and a score. Never an
    answer.
    """
    existing: list[dict[str, object]] = []
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        existing = list(loaded.get("unmatched", []))
    seen = {question_key(str(item.get("question", ""))) for item in existing}
    added = 0
    for result in results:
        if result.outcome == "match":
            continue
        key = question_key(result.question)
        if not key or key in seen:
            continue
        seen.add(key)
        existing.append(
            {
                "question": result.question.strip(),
                "closest": result.entry_id,
                "score": round(result.score, 2),
            }
        )
        added += 1
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump({"unmatched": existing}, sort_keys=False), encoding="utf-8"
        )
    return added
