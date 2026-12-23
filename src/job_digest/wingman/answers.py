"""The answers bank: prepared answers to common application-form questions.

The file lives in the gitignored ``private/`` folder. Errors name
the entry and the field, never the answer text.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ID_PATTERN = r"^[a-z][a-z0-9-]*$"


class AnswersError(ValueError):
    """The answers file is missing, unreadable or invalid."""


class AnswerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID_PATTERN)
    question: str
    variants: list[str] = Field(default_factory=list)
    kind: Literal["fact", "choice", "narrative"]
    answer: str
    profiles: dict[str, str] = Field(default_factory=dict)
    seen_on: list[str] = Field(default_factory=list)
    trust: Literal["high", "medium", "low"] | None = None

    @field_validator("answer")
    @classmethod
    def _answer_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("answer must not be blank")
        return value


class AnswersFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[AnswerEntry]


def _entry_id(raw: Any, index: object) -> str:
    """Best-effort id of the raw entry at ``index`` (ids are not secret)."""
    if isinstance(raw, dict) and isinstance(index, int):
        entries = raw.get("entries")
        if isinstance(entries, list) and index < len(entries):
            entry = entries[index]
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                return str(entry["id"])
    return f"#{index}"


def load_answers(path: Path) -> AnswersFile:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise AnswersError(
            f"{path}: cannot read answers file ({type(exc).__name__})"
        ) from None
    try:
        answers = AnswersFile.model_validate(raw)
    except ValidationError as exc:
        problems = []
        for error in exc.errors(include_input=False, include_url=False):
            loc = error["loc"]
            index = loc[1] if len(loc) > 1 else None
            field = ".".join(str(part) for part in loc[2:]) or "entry"
            problems.append(f"entry '{_entry_id(raw, index)}': {field}: {error['msg']}")
        raise AnswersError(f"{path}: " + "; ".join(problems)) from None
    seen: set[str] = set()
    for entry in answers.entries:
        if entry.id in seen:
            raise AnswersError(f"{path}: duplicate entry id '{entry.id}'")
        seen.add(entry.id)
    return answers
