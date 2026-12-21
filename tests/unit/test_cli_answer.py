from __future__ import annotations

import io
from pathlib import Path

import pytest
import yaml

from job_digest.cli import main

ANSWERS = """\
entries:
  - id: notice-period
    question: What is your notice period?
    variants: ["When can you start?"]
    kind: fact
    answer: 30 days.
  - id: portfolio
    question: Link to your portfolio
    kind: fact
    answer: https://example.com/me
    profiles:
      platform: https://example.com/platform
"""
QUESTIONS = """\
What is your notice period?

Notice period details
Describe a time you led a team
"""


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    answers = tmp_path / "private" / "answers.yaml"
    answers.parent.mkdir()
    answers.write_text(ANSWERS, encoding="utf-8")
    questions = tmp_path / "questions.txt"
    questions.write_text(QUESTIONS, encoding="utf-8")
    return answers, questions


def test_prints_each_outcome_and_a_summary(
    files: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    answers, questions = files
    code = main(["answer", str(questions), "--answers", str(answers)])
    out = capsys.readouterr().out
    assert code == 0
    assert "MATCH" in out and "30 days." in out
    assert "UNSURE" in out and "NO MATCH" in out
    assert "1 match, 1 unsure, 1 no match" in out


def test_unsure_and_no_match_never_print_an_answer(
    files: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    answers, questions = files
    questions.write_text("Notice period details\nDescribe a time you led a team\n")
    main(["answer", str(questions), "--answers", str(answers)])
    assert "30 days." not in capsys.readouterr().out


def test_records_unanswered_questions_next_to_the_answers_file(
    files: tuple[Path, Path],
) -> None:
    answers, questions = files
    main(["answer", str(questions), "--answers", str(answers)])
    data = yaml.safe_load((answers.parent / "unmatched.yaml").read_text())
    assert [item["question"] for item in data["unmatched"]] == [
        "Notice period details",
        "Describe a time you led a team",
    ]


def test_reads_standard_input_when_no_file_is_given(
    files: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers, _ = files
    monkeypatch.setattr("sys.stdin", io.StringIO("When can you start?\n"))
    assert main(["answer", "--answers", str(answers)]) == 0
    assert "30 days." in capsys.readouterr().out


def test_profile_flag_picks_the_override(
    files: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers, _ = files
    monkeypatch.setattr("sys.stdin", io.StringIO("Link to your portfolio\n"))
    main(["answer", "--answers", str(answers), "--profile", "platform"])
    assert "https://example.com/platform" in capsys.readouterr().out


def test_refuses_in_github_actions(
    files: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers, questions = files
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = main(["answer", str(questions), "--answers", str(answers)])
    captured = capsys.readouterr()
    assert code == 2
    assert "refuses to run in GitHub Actions" in captured.err
    assert "30 days." not in captured.out + captured.err
    assert not (answers.parent / "unmatched.yaml").exists()


def test_missing_answers_file_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    questions = tmp_path / "q.txt"
    questions.write_text("Anything?\n")
    code = main(["answer", str(questions), "--answers", str(tmp_path / "nope.yaml")])
    assert code == 1
    assert "answers" in capsys.readouterr().err


def test_invalid_answers_file_names_the_entry_not_the_answer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "answers.yaml"
    bad.write_text(
        "entries:\n  - {id: notice, question: Q, kind: essay, answer: SECRET-VALUE}\n"
    )
    questions = tmp_path / "q.txt"
    questions.write_text("Anything?\n")
    code = main(["answer", str(questions), "--answers", str(bad)])
    err = capsys.readouterr().err
    assert code == 1
    assert "notice" in err and "SECRET-VALUE" not in err
