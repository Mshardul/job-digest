"""Questions collected from application forms (labels and field types only)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class CollectedQuestion(BaseModel):
    """One form field. There is deliberately no field for a value."""

    model_config = ConfigDict(extra="forbid")

    label: str
    field_type: Literal[
        "text", "textarea", "select", "radio", "checkbox", "file", "other"
    ]
    required: bool
    options: list[str] = Field(default_factory=list)


def write_questions(
    source: str, questions: list[CollectedQuestion], out_dir: Path
) -> Path:
    """Write ``out_dir/<source>.yaml``, merging with any earlier file by label."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{source}.yaml"
    merged: dict[str, CollectedQuestion] = {}
    if path.exists():
        existing = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for item in existing.get("questions", []):
            question = CollectedQuestion.model_validate(item)
            merged[question.label] = question
    for question in questions:
        merged.setdefault(question.label, question)
    payload = {
        "questions": [q.model_dump(exclude_defaults=True) for q in merged.values()]
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path
