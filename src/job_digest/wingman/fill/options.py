"""Match a stored answer against option labels on a form field."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from job_digest.wingman.matcher import (
    MATCH_THRESHOLD,
    _similarity,
    normalize_tokens,
)


@dataclass(frozen=True)
class OptionPick:
    label: str | None
    outcome: Literal["match", "unsure"]


def pick_option(stored: str, labels: Sequence[str]) -> OptionPick:
    """Pick an option only when exactly one label scores MATCH with no tie."""
    if not labels:
        return OptionPick(label=None, outcome="unsure")
    stored_tokens = normalize_tokens(stored)
    matches = [
        label
        for label in labels
        if _similarity(stored_tokens, normalize_tokens(label)) >= MATCH_THRESHOLD
    ]
    if len(matches) == 1:
        return OptionPick(label=matches[0], outcome="match")
    return OptionPick(label=None, outcome="unsure")
