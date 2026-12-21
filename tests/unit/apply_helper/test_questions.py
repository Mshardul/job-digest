from __future__ import annotations

from pathlib import Path

import yaml

from job_digest.apply_helper.questions import CollectedQuestion, write_questions


def _q(
    label: str, field_type: str = "text", required: bool = True
) -> CollectedQuestion:
    return CollectedQuestion.model_validate(
        {"label": label, "field_type": field_type, "required": required}
    )


def test_writes_labels_and_types(tmp_path: Path) -> None:
    path = write_questions(
        "example-source",
        [_q("Notice period"), _q("Cover letter", "textarea", False)],
        tmp_path / "questions",
    )
    assert path == tmp_path / "questions" / "example-source.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["questions"] == [
        {"label": "Notice period", "field_type": "text", "required": True},
        {"label": "Cover letter", "field_type": "textarea", "required": False},
    ]


def test_second_write_merges_without_duplicates(tmp_path: Path) -> None:
    out = tmp_path / "questions"
    write_questions("example-source", [_q("A"), _q("B")], out)
    path = write_questions("example-source", [_q("B"), _q("C")], out)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert [item["label"] for item in data["questions"]] == ["A", "B", "C"]


def test_model_has_no_value_field() -> None:
    assert "value" not in CollectedQuestion.model_fields
