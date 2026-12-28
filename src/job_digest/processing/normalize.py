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

# Words that may be cut from the end of a title. Anything else after a dash is
# part of the title.
LOCATIONS = frozenset(
    """remote worldwide anywhere global apac emea latam asia europe eu africa
    india germany france spain poland portugal netherlands ireland italy romania
    us usa uk canada mexico brazil argentina colombia australia japan singapore
    philippines bangalore bengaluru hyderabad pune mumbai delhi gurgaon chennai
    gurugram noida
    """.split()
) | {"united states", "united kingdom", "north america", "latin america", "new delhi"}

CITIES_IN_INDIA = frozenset(
    """bangalore bengaluru hyderabad pune mumbai delhi gurgaon chennai
    gurugram noida""".split()
) | {"new delhi"}
ANYWHERE_WORDS = frozenset({"remote", "worldwide", "anywhere", "global"})
# "Remote" alone says nothing about where, so it is not one of these.
NO_RESTRICTION_WORDS = (ANYWHERE_WORDS - {"remote"}) | {"anywhere in the world"}
REGION_NAMES = {
    "us": "United States",
    "usa": "United States",
    "uk": "United Kingdom",
    "apac": "APAC",
    "emea": "EMEA",
    "latam": "LATAM",
    "eu": "EU",
}
# Text in brackets, between pipes, or after a spaced dash.
TITLE_TAG = re.compile(
    r"[\(\[]([^\)\]]*)[\)\]]|\|([^|\(\)]*)|(?:\s[-–—]\s)([^|\(\)-]*)"
)
REMOTE_BRACKETS = re.compile(r"\s*[\(\[]\s*remote[^\)\]]*[\)\]]\s*", re.IGNORECASE)
# A dash counts as a separator only with a space beside it, never in "Back-End".
DASH_SEPARATOR = re.compile(r"\s+[-–—]\s*|\s*[-–—]\s+")
LOCATION_SEPARATOR = re.compile(rf"[,/|()\[\];]|{DASH_SEPARATOR.pattern}")
REMOTE_IN = re.compile(r"^remote\s+(in|within)\s+", re.IGNORECASE)
# Spellings that mean the same role.
COMPOUNDS = (
    (re.compile(r"\bback[\s-]+end\b"), "backend"),
    (re.compile(r"\bfull[\s-]+stack\b"), "fullstack"),
)


def _is_location(text: str) -> bool:
    parts = [part.strip(" .").lower() for part in re.split(r"[,/|]", text)]
    return all(part in LOCATIONS for part in parts)


def _strip_location_suffix(title: str) -> str:
    while separators := list(DASH_SEPARATOR.finditer(title)):
        last = separators[-1]
        if not _is_location(title[last.end() :]):
            break
        title = title[: last.start()]
    return title


def title_regions(title: str) -> list[str]:
    """Places a title is tagged with, such as "(Mexico)" or "| USA |".

    A tag counts only if every part of it is a known place or remote word.
    """
    found: list[str] = []
    for match in TITLE_TAG.finditer(title):
        tag = next((group for group in match.groups() if group), "")
        if not tag.strip() or not _is_location(tag):
            continue
        for part in re.split(r"[,/]", tag):
            key = part.strip(" .").lower()
            if key in ANYWHERE_WORDS:
                continue
            if key in CITIES_IN_INDIA:
                region = "India"
            else:
                region = REGION_NAMES.get(key, key.title())
            if region not in found:
                found.append(region)
    return found


def location_regions(text: str) -> list[str]:
    """Regions from a source's free-text location. Empty means no restriction."""
    found: list[str] = []
    for raw in LOCATION_SEPARATOR.split(text):
        part = REMOTE_IN.sub("", raw.strip().strip(" ."))
        key = part.lower()
        if key in NO_RESTRICTION_WORDS:
            return []
        if not key or key == "remote":
            continue
        if key in CITIES_IN_INDIA:
            region = "India"
        else:
            region = REGION_NAMES.get(key, part)
        if region not in found:
            found.append(region)
    return found


def normalize_title(title: str) -> str:
    text = REMOTE_BRACKETS.sub(" ", title.strip()).strip()
    text = _strip_location_suffix(text).lower()
    for pattern, replacement in COMPOUNDS:
        text = pattern.sub(replacement, text)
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
