from __future__ import annotations

from job_digest.processing.normalize import (
    infer_seniority,
    normalize_company,
    normalize_title,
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
