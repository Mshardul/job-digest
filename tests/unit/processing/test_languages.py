from __future__ import annotations

import pytest

from job_digest.processing.languages import language_penalty_applies
from tests.unit.processing.helpers import make_job


def _applies(
    primary: list[str],
    *,
    title: str = "Backend Engineer",
    tags: list[str] | None = None,
    description: str = "",
) -> bool:
    job = make_job(title=title, tags=tags or [], description=description)
    return language_penalty_applies(job, primary)


def test_other_language_in_description_applies() -> None:
    assert _applies(["TypeScript"], description="You write Java services.")


def test_other_language_in_title_applies() -> None:
    assert _applies(["Python"], title="Senior Java Engineer")


def test_other_language_in_tags_applies() -> None:
    assert _applies(["Python"], tags=["Rust"])


def test_primary_language_anywhere_cancels() -> None:
    assert not _applies(["Python", "Go"], description="Python or Java experience.")
    assert not _applies(["Python"], tags=["Python"], description="We use Java too.")
    assert not _applies(["Python"], title="Python Engineer", description="Java.")


def test_no_known_language_does_not_apply() -> None:
    assert not _applies(["Python"], description="Build reliable systems.")


def test_empty_primary_languages_never_applies() -> None:
    assert not _applies([], description="Java Java Java")


def test_primary_language_match_is_case_insensitive() -> None:
    assert not _applies(["python"], description="We use PYTHON and Java.")


def test_javascript_and_typescript_are_one_family() -> None:
    assert not _applies(["TypeScript"], description="Node.js and JavaScript.")
    assert not _applies(["JavaScript"], description="Strict TypeScript codebase.")
    assert _applies(["Python"], description="A JavaScript codebase.")


def test_java_does_not_match_javascript() -> None:
    assert not _applies(["Python"], description="JavaScript only. Python too.")
    assert _applies(["Kotlin"], description="JavaScript frontend.")


@pytest.mark.parametrize(
    "description",
    [
        "Go to market with our product.",
        "We move at a swift pace.",
        "Time and rust never sleep.",
        "Let's go build things.",
    ],
)
def test_ambiguous_names_in_prose_do_not_apply(description: str) -> None:
    assert not _applies(["Python"], description=description)


def test_bare_go_counts_only_in_title_or_tags() -> None:
    assert _applies(["Python"], tags=["Go"])
    assert _applies(["Python"], title="Go Backend Engineer")
    assert not _applies(["Python"], description="Experience with Go is useful.")


def test_golang_alias_counts_anywhere() -> None:
    assert _applies(["Python"], description="You will write Golang services.")


def test_primary_go_matches_golang_and_title_go() -> None:
    assert not _applies(["Go"], description="You will write Golang services.")
    assert not _applies(["Go"], title="Go Engineer", description="Rust too.")


def test_symbol_languages() -> None:
    assert _applies(["Python"], description="Modern C++ and C#.")
    assert not _applies(["C#"], description="C# services.")


def test_unknown_primary_language_still_cancels_by_name() -> None:
    assert not _applies(["Zig"], description="Zig and Java.")
