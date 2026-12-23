from __future__ import annotations

from pathlib import Path

import pytest

from job_digest.wingman.answers import AnswersError, load_answers

EXAMPLE = (
    Path(__file__).resolve().parents[3] / "private.example" / "answers.example.yaml"
)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "answers.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_file_is_valid() -> None:
    answers = load_answers(EXAMPLE)
    assert len(answers.entries) >= 5
    assert {entry.kind for entry in answers.entries} == {"fact", "choice", "narrative"}


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "entries:\n"
        "  - {id: notice, question: Q, kind: fact, answer: A}\n"
        "  - {id: notice, question: Q2, kind: fact, answer: B}\n",
    )
    with pytest.raises(AnswersError, match="notice"):
        load_answers(path)


def test_blank_answer_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "entries:\n  - {id: notice, question: Q, kind: fact, answer: '  '}\n"
    )
    with pytest.raises(AnswersError, match="notice"):
        load_answers(path)


def test_unknown_kind_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "entries:\n  - {id: notice, question: Q, kind: essay, answer: A}\n"
    )
    with pytest.raises(AnswersError, match="notice"):
        load_answers(path)


def test_error_never_contains_answer_text(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "entries:\n  - {id: Bad_Id, question: Q, kind: fact, answer: SECRET-VALUE}\n",
    )
    with pytest.raises(AnswersError) as excinfo:
        load_answers(path)
    assert "SECRET-VALUE" not in str(excinfo.value)


def test_trust_defaults_to_none(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "entries:\n  - {id: notice, question: Q, kind: fact, answer: A}\n",
    )
    answers = load_answers(path)
    assert answers.entries[0].trust is None


def test_trust_accepts_high_medium_low(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "entries:\n"
        "  - {id: a, question: Q, kind: fact, answer: A, trust: high}\n"
        "  - {id: b, question: Q, kind: fact, answer: B, trust: medium}\n"
        "  - {id: c, question: Q, kind: fact, answer: C, trust: low}\n",
    )
    answers = load_answers(path)
    assert [entry.trust for entry in answers.entries] == ["high", "medium", "low"]


def test_bad_trust_error_names_entry_not_answer(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "entries:\n"
        "  - {id: notice, question: Q, kind: fact, "
        "answer: SECRET-VALUE, trust: High}\n",
    )
    with pytest.raises(AnswersError) as excinfo:
        load_answers(path)
    message = str(excinfo.value)
    assert "notice" in message
    assert "trust" in message
    assert "SECRET-VALUE" not in message
