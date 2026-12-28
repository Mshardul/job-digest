"""Turn whatever was pasted into the box into form questions."""

from __future__ import annotations

from typing import Literal

from job_digest.wingman.questions import CollectedQuestion
from job_digest.wingman.web.html_form import parse_form
from job_digest.wingman.web.result import NO_QUESTIONS, FormResult, InputError

__all__ = ["FormResult", "InputError", "detect_kind", "read_input"]


def detect_kind(text: str) -> Literal["url", "html", "text"]:
    stripped = text.strip()
    if stripped.startswith("<"):
        return "html"
    one_word = len(stripped.split()) == 1
    if one_word and stripped.startswith(("http://", "https://")):
        return "url"
    return "text"


def read_input(text: str) -> FormResult:
    kind = detect_kind(text)
    if kind == "html":
        return parse_form(text)
    if kind == "url":
        raise InputError("Links are not supported yet. Paste questions or HTML.")
    questions = [
        CollectedQuestion(label=line.strip(), field_type="text", required=False)
        for line in text.splitlines()
        if line.strip()
    ]
    return FormResult(questions, () if questions else (NO_QUESTIONS,))
