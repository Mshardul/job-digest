from __future__ import annotations

import pytest

from job_digest.processing.normalize import (
    infer_seniority,
    normalize_company,
    normalize_title,
    title_regions,
)


def test_normalize_title_expands_sr_and_strips_remote_suffix() -> None:
    assert (
        normalize_title("Sr. Backend Eng. (Remote) – India")
        == "senior backend engineer"
    )


def test_normalize_company_strips_punctuation_and_case() -> None:
    assert normalize_company("Acme, Corp.") == "acme corp"


def test_infer_seniority_from_title_keywords() -> None:
    assert infer_seniority("Staff Engineer") == "staff"
    assert infer_seniority("Backend Engineer") is None


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Back-End Developer", "senior backend developer"),
        ("Back End Engineer", "backend engineer"),
        ("Senior Full-Stack Engineer", "senior fullstack engineer"),
        ("AI-native Backend Engineer", "ai native backend engineer"),
        ("Engineering Manager - Payments", "engineering manager payments"),
        ("Platform Engineer- India", "platform engineer"),
        ("Tech Lead - Remote, APAC", "tech lead"),
        ("Tech Lead - CORE - India", "tech lead core"),
    ],
)
def test_normalize_title_cuts_only_location_suffixes(title: str, expected: str) -> None:
    assert normalize_title(title) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Software Engineer (Mexico)", ["Mexico"]),
        ("Senior Backend Engineer | US | Remote", ["United States"]),
        ("Engineering Manager (Remote, Canada)", ["Canada"]),
        ("Founding Engineer (INDIA)", ["India"]),
        ("Tech Lead - Bengaluru", ["India"]),
        ("Backend Engineer (Go)", []),
        ("Senior Engineer (Python) - Payments", []),
        ("Tech Lead (Remote)", []),
    ],
)
def test_title_regions_reads_only_place_tags(title: str, expected: list[str]) -> None:
    assert title_regions(title) == expected
