from __future__ import annotations

import pytest

from job_digest.models.job import Job
from job_digest.processing.dupes import (
    find_exact,
    find_near,
    format_dupes,
    format_summary,
)
from job_digest.processing.normalize import normalize_company
from tests.unit.processing.helpers import make_job


def _job(i: str, company: str, title: str, source: str = "himalayas") -> Job:
    return make_job(
        source=source,
        source_job_id=i,
        company=company,
        company_normalized=normalize_company(company),
        title=title,
    )


def test_exact_groups_need_two_listings() -> None:
    jobs = [
        _job("1", "Acme", "Backend Engineer"),
        _job("2", "Acme", "Backend Engineer (Remote)", "wwr"),
        _job("3", "Acme", "Data Engineer"),
    ]
    assert [[j.source_job_id for j in g] for g in find_exact(jobs)] == [["1", "2"]]


@pytest.mark.parametrize("other", ["Acme Inc", "Acme Pvt Ltd", "Acme Labs"])
def test_company_variants_are_near(other: str) -> None:
    jobs = [_job("1", "Acme", "Backend Engineer"), _job("2", other, "Backend Engineer")]
    assert len(find_near(jobs)) == 1


@pytest.mark.parametrize(
    ("title", "near"),
    [
        ("Backend Engineer Senior Platform", True),  # 3 of 4 words
        ("Senior Backend Engineer Payments Team", True),  # 3 of 5, the limit
        ("Senior Data Engineer", False),  # 2 of 4
    ],
)
def test_title_share_limit(title: str, near: bool) -> None:
    jobs = [_job("1", "Acme", "Senior Backend Engineer"), _job("2", "Acme", title)]
    assert bool(find_near(jobs)) is near


@pytest.mark.parametrize(
    ("left", "right"),
    [("Acme", "Acmex"), ("Acme Labs", "Acme Studio"), ("Limited", "Co")],
)
def test_different_companies_are_not_near(left: str, right: str) -> None:
    jobs = [_job("1", left, "Backend Engineer"), _job("2", right, "Backend Engineer")]
    assert find_near(jobs) == []


def test_empty_company_or_title_is_left_out() -> None:
    jobs = [
        _job("1", "", "Backend Engineer"),
        _job("2", "", "Backend Engineer"),
        _job("3", "Acme", "(Remote)"),
        _job("4", "Acme", "(Remote)"),
    ]
    assert find_exact(jobs) == []
    assert find_near(jobs) == []


def test_many_copies_make_one_pair() -> None:
    jobs = [_job(str(i), "Acme", "Backend Engineer") for i in range(3)]
    jobs.append(_job("9", "Acme Inc", "Backend Engineer"))
    assert len(find_near(jobs)) == 1


def test_report_labels_and_orders_cross_source_first() -> None:
    jobs = [
        _job("1", "Aaa", "Backend Engineer"),
        _job("2", "Aaa", "Backend Engineer"),
        _job("3", "Zzz", "Backend\nEngineer\x1b"),
        _job("4", "Zzz", "Backend Engineer", "wwr"),
    ]
    lines = format_dupes(jobs)
    heads = [line for line in lines if line.endswith("-source")]
    assert [h.split()[-1] for h in heads] == ["cross-source", "same-source"]
    assert all(line.isprintable() for line in lines if line)
    assert lines[-1] == "4 listings, 2 exact groups (1 cross-source), 0 near pairs"


def test_report_on_no_jobs() -> None:
    assert (
        format_dupes([])[-1]
        == "0 listings, 0 exact groups (0 cross-source), 0 near pairs"
    )


def test_unknown_regions_are_not_shown_as_anywhere() -> None:
    jobs = [
        _job(i, "Acme", "Backend Engineer").model_copy(update={"regions": []})
        for i in ("1", "2")
    ]
    text = "\n".join(format_dupes(jobs))
    assert "anywhere" not in text
    assert "| \u2013 |" in text


def test_report_says_what_the_digest_sends() -> None:
    note = "The digest sends one of each group posted within the maximum job age."
    assert note in format_dupes([])


def test_near_pair_shows_which_listing_is_on_which_side() -> None:
    jobs = [
        _job("1", "Acme", "Backend Engineer"),
        _job("2", "Acme Inc", "Backend Engineer", "wwr"),
    ]
    lines = format_dupes(jobs)
    at = lines.index("  vs")
    assert "Acme |" in lines[at - 1]
    assert "Acme Inc |" in lines[at + 1]


def _placed(i: str, company: str, source: str, regions: list[str]) -> Job:
    return _job(i, company, "Backend Engineer", source).model_copy(
        update={"regions": regions}
    )


def test_summary_counts_by_source_and_region() -> None:
    jobs = [
        _placed("1", "Aaa", "himalayas", ["India", "Spain"]),
        _placed("2", "Aaa", "wwr", ["India"]),
        _placed("3", "Bbb", "himalayas", ["Spain"]),
        _placed("4", "Bbb", "himalayas", ["Poland"]),
        _placed("5", "Bbb", "himalayas", []),
        _placed("6", "Bbb Inc", "wwr", []),
    ]
    rows = [line.split() for line in format_summary(jobs, 30)]
    assert rows[0] == "6 listings from 2 sources, last 30 days".split()
    at = rows.index("Exact matches groups same region different or unknown".split())
    assert rows[at + 1] == ["cross-source", "1", "1", "0"]
    assert rows[at + 2] == ["same-source", "1", "0", "1"]
    at = rows.index(["Near", "matches", "pairs"])
    assert rows[at + 1] == ["cross-source", "1"]
    assert rows[at + 2] == ["same-source", "0"]
    assert rows[-1] == ["Most", "repeated:", "Bbb", "(3),", "Aaa", "(2)"]


def test_summary_of_no_jobs_has_no_most_repeated_line() -> None:
    lines = format_summary([], 30)
    assert lines[0] == "0 listings from 0 sources, last 30 days"
    assert not any(line.startswith("Most repeated") for line in lines)
