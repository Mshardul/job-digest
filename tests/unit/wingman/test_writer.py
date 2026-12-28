from __future__ import annotations

from pathlib import Path

import pytest

from job_digest.wingman.answers import AnswersError, load_answers
from job_digest.wingman.writer import (
    AddEntry,
    AddVariant,
    SetAnswer,
    change_answers,
)

FILE = """\
# My answers. Keep this comment.
entries:
  - id: notice-period
    question: What is your notice period?
    variants:
      - When can you start?
    kind: fact
    answer: "30 days."  # agreed
    trust: high

  - id: salary
    question: What is your expected salary?
    kind: fact
    answer: Open to discussion.
    profiles:
      backend: Depends on the team.
"""


@pytest.fixture
def path(tmp_path: Path) -> Path:
    file = tmp_path / "answers.yaml"
    file.write_text(FILE, encoding="utf-8")
    return file


def entry(path: Path, entry_id: str):  # type: ignore[no-untyped-def]
    return next(e for e in load_answers(path).entries if e.id == entry_id)


def test_a_preview_writes_nothing(path: Path) -> None:
    preview = change_answers(path, [AddVariant("salary", "Pay?")], write=False)
    assert path.read_text("utf-8") == FILE
    assert list(path.parent.iterdir()) == [path]
    assert preview.startswith("- id: salary\n")
    assert "    - Pay?" in preview
    assert "notice-period" not in preview


def test_a_write_keeps_comments_layout_and_a_backup(path: Path) -> None:
    change_answers(path, [AddVariant("notice-period", "How soon?")], write=True)
    text = path.read_text("utf-8")
    assert text == FILE.replace(
        "      - When can you start?\n",
        "      - When can you start?\n      - How soon?\n",
    )
    assert (path.parent / "answers.yaml.bak").read_text("utf-8") == FILE


def test_a_flat_list_stays_flat(tmp_path: Path) -> None:
    file = tmp_path / "answers.yaml"
    flat = "entries:\n- id: a\n  question: Q one\n  kind: fact\n  answer: x\n"
    file.write_text(flat, encoding="utf-8")
    change_answers(file, [SetAnswer("a", "y")], write=True)
    assert file.read_text("utf-8") == flat.replace("answer: x", "answer: y")


def test_the_default_and_a_profile_answer_are_separate(path: Path) -> None:
    change_answers(path, [SetAnswer("salary", "New default.")], write=True)
    assert entry(path, "salary").profiles == {"backend": "Depends on the team."}
    change_answers(path, [SetAnswer("salary", "For leads.", "lead")], write=True)
    saved = entry(path, "salary")
    assert saved.answer == "New default."
    assert saved.profiles == {"backend": "Depends on the team.", "lead": "For leads."}


def test_a_wording_is_not_added_twice(path: Path) -> None:
    change_answers(
        path, [AddVariant("notice-period", "when can you START")], write=True
    )
    assert entry(path, "notice-period").variants == ["When can you start?"]


def test_a_new_entry_reads_back(path: Path) -> None:
    fields = {
        "id": "team-led",
        "question": "Describe a team you led",
        "kind": "narrative",
        "answer": "Line one: yes.\nLine two.",
        "variants": ["Tell us about a team"],
        "profiles": {"backend": "Five people."},
        "trust": "low",
        "seen_on": ["example"],
    }
    preview = change_answers(path, [AddEntry(fields)], write=True)
    saved = entry(path, "team-led")
    assert saved.answer == fields["answer"]
    assert (saved.variants, saved.trust) == (["Tell us about a team"], "low")
    assert preview.startswith("- id: team-led\n")
    assert path.read_text("utf-8").startswith("# My answers. Keep this comment.\n")


def test_empty_optional_fields_are_left_out(path: Path) -> None:
    fields = {
        "id": "x",
        "question": "Q?",
        "kind": "fact",
        "answer": "a",
        "variants": [],
        "profiles": {},
        "trust": None,
        "seen_on": [],
    }
    preview = change_answers(path, [AddEntry(fields)], write=False)
    assert preview == "- id: x\n  question: Q?\n  kind: fact\n  answer: a\n"


@pytest.mark.parametrize(
    "change",
    [
        AddEntry({"id": "salary", "question": "Q", "kind": "fact", "answer": "a"}),
        AddEntry({"id": "Bad Id", "question": "Q", "kind": "fact", "answer": "a"}),
        AddEntry({"id": "y", "question": "Q", "kind": "fact", "answer": " "}),
        SetAnswer("salary", "  "),
        SetAnswer("missing", "secret words"),
        AddVariant("missing", "Q"),
    ],
)
def test_a_bad_change_leaves_the_file_alone(path: Path, change: object) -> None:
    with pytest.raises(AnswersError) as caught:
        change_answers(path, [change], write=True)  # type: ignore[list-item]
    assert path.read_text("utf-8") == FILE
    assert "secret words" not in str(caught.value)
    assert "Open to discussion" not in str(caught.value)


def test_a_failed_replace_keeps_the_original(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("job_digest.wingman.writer.os.replace", fail)
    with pytest.raises(OSError):
        change_answers(path, [SetAnswer("salary", "z")], write=True)
    assert path.read_text("utf-8") == FILE
    assert sorted(p.name for p in path.parent.iterdir()) == [
        "answers.yaml",
        "answers.yaml.bak",
    ]


@pytest.mark.parametrize("word", ["Yes", "No", "on", "off", "12:30", "2026-01-01"])
def test_text_that_looks_like_another_type_stays_text(path: Path, word: str) -> None:
    changes = [
        SetAnswer("salary", word),
        SetAnswer("salary", word, "lead"),
        AddVariant("salary", word),
        AddEntry({"id": "new", "question": word, "kind": "fact", "answer": word}),
    ]
    change_answers(path, changes, write=True)
    assert entry(path, "salary").answer == word
    assert entry(path, "salary").profiles["lead"] == word
    assert entry(path, "new").question == word


@pytest.mark.parametrize("text", ["a\nb\x07c", "a\nb\x85c"])
def test_text_the_file_cannot_hold_is_refused(path: Path, text: str) -> None:
    with pytest.raises(AnswersError):
        change_answers(path, [SetAnswer("salary", text)], write=True)
    assert path.read_text("utf-8") == FILE
    assert list(path.parent.iterdir()) == [path]


def test_a_lone_carriage_return_is_a_new_line(path: Path) -> None:
    change_answers(path, [SetAnswer("salary", "one\rtwo")], write=True)
    assert entry(path, "salary").answer == "one\ntwo"


def test_saving_the_same_thing_twice_keeps_the_backup(path: Path) -> None:
    change_answers(path, [SetAnswer("salary", "New.")], write=True)
    change_answers(path, [SetAnswer("salary", "New.")], write=True)
    assert (path.parent / "answers.yaml.bak").read_text("utf-8") == FILE


@pytest.mark.parametrize(
    "shared",
    [
        "    profiles: &p\n      x: one\n  - id: b\n    question: B?\n"
        "    kind: fact\n    answer: y\n    profiles: *p\n",
        "    profiles: &p\n      x: one\n  - id: b\n    question: B?\n"
        "    kind: fact\n    answer: y\n    profiles:\n      <<: *p\n",
    ],
)
def test_an_anchor_never_changes_a_second_entry(tmp_path: Path, shared: str) -> None:
    file = tmp_path / "answers.yaml"
    text = "entries:\n  - id: a\n    question: A?\n    kind: fact\n    answer: x\n"
    file.write_text(text + shared, encoding="utf-8")
    owner = "b" if "<<" in shared else "a"
    try:
        change_answers(file, [SetAnswer(owner, "two", "x")], write=True)
    except AnswersError:
        assert file.read_text("utf-8") == text + shared
    other = "a" if owner == "b" else "b"
    assert entry(file, other).profiles == {"x": "one"}


def test_a_symlinked_file_stays_a_link(path: Path, tmp_path: Path) -> None:
    link = tmp_path / "private" / "answers.yaml"
    link.parent.mkdir()
    link.symlink_to(path)
    change_answers(link, [SetAnswer("salary", "New.")], write=True)
    assert link.is_symlink()
    assert entry(path, "salary").answer == "New."
    assert (link.parent / "answers.yaml.bak").read_text("utf-8") == FILE
