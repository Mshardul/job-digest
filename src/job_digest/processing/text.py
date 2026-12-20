"""Whole-word and phrase matching helpers."""

from __future__ import annotations

import re


def compile_term(term: str, *, case_sensitive: bool = False) -> re.Pattern[str]:
    escaped = re.escape(term.strip())
    if term[:1].isalnum() or term[:1] == "_":
        left = r"\b"
    else:
        left = r"(?<!\w)"
    if term[-1:].isalnum() or term[-1:] == "_":
        right = r"\b"
    else:
        right = r"(?!\w)"
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(left + escaped + right, flags)


def contains_term(text: str, term: str, *, case_sensitive: bool = False) -> bool:
    if not term.strip() or not text:
        return False
    return compile_term(term, case_sensitive=case_sensitive).search(text) is not None


def find_term(
    text: str, term: str, *, case_sensitive: bool = False
) -> re.Match[str] | None:
    if not term.strip() or not text:
        return None
    return compile_term(term, case_sensitive=case_sensitive).search(text)
