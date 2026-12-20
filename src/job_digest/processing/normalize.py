"""Title, company and seniority normalization."""

from __future__ import annotations

import re

ABBREVIATIONS = {
    "sr": "senior",
    "jr": "junior",
    "eng": "engineer",
}

SENIORITY_KEYWORDS = (
    "principal",
    "staff",
    "lead",
    "senior",
    "junior",
    "intern",
    "director",
    "manager",
)

REMOTE_SUFFIX = re.compile(
    r"""
    (?:\s*[\(\[]\s*remote[^\)\]]*[\)\]]\s*)
    |(?:\s*[-–—]\s*(?:remote|worldwide|anywhere)(?:\s*,\s*[\w\s]+)?\s*$)
    |(?:\s*[-–—]\s*[A-Za-z][\w\s]*$)
    """,
    re.IGNORECASE | re.VERBOSE,
)


def normalize_title(title: str) -> str:
    text = title.strip()
    text = REMOTE_SUFFIX.sub("", text)
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    words = []
    for word in text.split():
        words.append(ABBREVIATIONS.get(word, word))
    return " ".join(words)


def normalize_company(name: str) -> str:
    text = name.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def infer_seniority(title: str) -> str | None:
    lowered = title.lower()
    for keyword in SENIORITY_KEYWORDS:
        if re.search(rf"\b{re.escape(keyword)}\b", lowered):
            return keyword
    return None
