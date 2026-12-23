"""Detect programming languages named in a job (SPEC §7.5)."""

from __future__ import annotations

from dataclasses import dataclass

from job_digest.models.job import Job
from job_digest.processing.text import contains_term


@dataclass(frozen=True)
class Term:
    text: str
    case_sensitive: bool = False
    # Ambiguous words count only in the title or tags, not in running prose.
    title_tags_only: bool = False


@dataclass(frozen=True)
class Language:
    name: str
    terms: tuple[Term, ...]
    # Languages in one family stand in for each other.
    family: str


def _plain(name: str, *aliases: str, family: str | None = None) -> Language:
    terms = tuple(Term(text) for text in (name, *aliases))
    return Language(name, terms, family or name.lower())


LANGUAGES: tuple[Language, ...] = (
    _plain("Python"),
    _plain("Java"),
    _plain("Kotlin"),
    _plain("Scala"),
    Language(
        "Go",
        (Term("Golang"), Term("Go", case_sensitive=True, title_tags_only=True)),
        "go",
    ),
    Language("Rust", (Term("Rust", case_sensitive=True),), "rust"),
    _plain("Ruby"),
    _plain("PHP"),
    _plain("C#"),
    _plain("C++"),
    Language("Swift", (Term("Swift", case_sensitive=True),), "swift"),
    _plain("Objective-C"),
    Language("Dart", (Term("Dart", case_sensitive=True),), "dart"),
    _plain("Elixir"),
    _plain("Erlang"),
    _plain("Haskell"),
    _plain("Clojure"),
    _plain("Perl"),
    _plain("Lua"),
    _plain("JavaScript", family="javascript"),
    _plain("TypeScript", family="javascript"),
)

_BY_NAME = {language.name.casefold(): language for language in LANGUAGES}


def _mentions(language: Language, title_tags: str, full_text: str) -> bool:
    for term in language.terms:
        text = title_tags if term.title_tags_only else full_text
        if contains_term(text, term.text, case_sensitive=term.case_sensitive):
            return True
    return False


def _primary_mentioned(primary: str, full_text: str) -> bool:
    known = _BY_NAME.get(primary.strip().casefold())
    if known is None:
        return contains_term(full_text, primary)
    for language in LANGUAGES:
        if language.family != known.family:
            continue
        for term in language.terms:
            # A primary language counts wherever it appears, so "Go" in prose cancels.
            if contains_term(full_text, term.text, case_sensitive=term.case_sensitive):
                return True
    return False


def language_penalty_applies(job: Job, primary_languages: list[str]) -> bool:
    """True when the job names a known language and none of the primary ones."""
    if not primary_languages:
        return False
    title_tags = " ".join([job.title, *job.tags])
    full_text = f"{title_tags}\n{job.description}"
    if any(_primary_mentioned(item, full_text) for item in primary_languages):
        return False
    return any(_mentions(language, title_tags, full_text) for language in LANGUAGES)
