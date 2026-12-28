"""What reading a pasted input produces."""

from __future__ import annotations

from dataclasses import dataclass

from job_digest.wingman.questions import CollectedQuestion

NO_QUESTIONS = "No questions found"


class InputError(ValueError):
    """The pasted input cannot be read."""


@dataclass(frozen=True)
class FormResult:
    questions: list[CollectedQuestion]
    notes: tuple[str, ...] = ()
