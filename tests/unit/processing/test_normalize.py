from __future__ import annotations

import pytest

from job_digest.processing.normalize import (
    infer_seniority,
    location_regions,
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


def test_location_regions() -> None:
    assert location_regions("Chennai, ") == ["India"]
    assert location_regions("Bengaluru, Karnataka, India") == ["India", "Karnataka"]
    assert location_regions("APAC,  EMEA,  USA") == ["APAC", "EMEA", "United States"]
    assert location_regions("Toronto") == ["Toronto"]
    assert location_regions("Anywhere") == []
    assert location_regions("Remote, Worldwide") == []
    assert location_regions("") == []
    assert location_regions("New Delhi, ") == ["India"]
    assert location_regions("Gurugram / Noida") == ["India"]
    assert location_regions("Chennai\xa0") == ["India"]
    assert location_regions("\xa0") == []


def test_location_worldwide_phrases_and_remote_brackets() -> None:
    assert location_regions("Anywhere in the World") == []
    assert location_regions("Anywhere, USA") == []
    assert location_regions("India (Remote)") == ["India"]
    assert location_regions("Remote, USA") == ["United States"]


def test_location_bracket_naming_a_place_keeps_the_restriction() -> None:
    assert location_regions("(Remote, US)") == ["United States"]
    assert location_regions("USA (Remote, Canada)") == ["United States", "Canada"]
    assert location_regions("[Remote - US only]") == ["US only"]


@pytest.mark.parametrize(
    "text",
    [
        "Remote - India",
        "India - Remote",
        "Remote – India",
        "Remote; India",
        "Remote in India",
        "Remote within India",
    ],
)
def test_location_separators_and_remote_in(text: str) -> None:
    assert location_regions(text) == ["India"]


def test_location_hyphenated_name_is_not_split() -> None:
    assert location_regions("Timor-Leste") == ["Timor-Leste"]
