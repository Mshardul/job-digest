from __future__ import annotations

from job_digest.processing.regions import is_region_eligible, resolve_regions
from tests.unit.processing.helpers import make_job


def test_structured_regions_used_first() -> None:
    job = make_job(
        regions=["India"],
        description="This role is US only.",
    )
    regions, source = resolve_regions(job)
    assert regions == ["India"]
    assert source == "structured"


def test_empty_structured_list_means_worldwide() -> None:
    job = make_job(regions=["Worldwide"], description="Remote role.")
    regions, source = resolve_regions(job)
    assert regions == ["Worldwide"]
    assert source == "structured"
    assert not is_region_eligible(regions, ["India"])
    assert is_region_eligible(regions, ["India", "Worldwide"])
    assert is_region_eligible([], ["India"])


def test_description_keyword_us_only() -> None:
    job = make_job(regions=[], description="Candidates must be US only.")
    regions, source = resolve_regions(job)
    assert source == "description"
    assert any(region.lower() in {"us", "united states", "usa"} for region in regions)


def test_unparseable_regions_kept_as_unknown() -> None:
    job = make_job(regions=[], description="Join our remote team.")
    regions, source = resolve_regions(job)
    assert regions == []
    assert source == "none"
    assert is_region_eligible(regions, ["India"])


def test_us_only_not_eligible_for_india_profile() -> None:
    assert not is_region_eligible(["United States"], ["India", "APAC", "Worldwide"])


def test_us_and_india_eligible() -> None:
    assert is_region_eligible(
        ["United States", "India"], ["India", "APAC", "Worldwide"]
    )
