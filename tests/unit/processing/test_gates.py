from __future__ import annotations

from datetime import timedelta

from job_digest.processing.gates import evaluate_gates
from tests.unit.processing.helpers import NOW, make_job, make_profile


def test_java_excludes_java_developer_not_javascript() -> None:
    profile = make_profile()
    java = make_job(title="Java Developer", title_normalized="java developer")
    javascript = make_job(
        title="JavaScript Engineer", title_normalized="javascript engineer"
    )
    java_lead = make_job(title="Java Tech Lead", title_normalized="java tech lead")
    javascript_lead = make_job(
        title="JavaScript Tech Lead", title_normalized="javascript tech lead"
    )
    assert evaluate_gates(java, profile, NOW, 30, set()) == "role"
    assert evaluate_gates(javascript, profile, NOW, 30, set()) == "role"
    assert evaluate_gates(java_lead, profile, NOW, 30, set()) == "excluded_role"
    assert evaluate_gates(javascript_lead, profile, NOW, 30, set()) is None


def test_title_outside_role_tiers_is_excluded() -> None:
    profile = make_profile()
    job = make_job(
        title="Account Executive",
        title_normalized="account executive",
    )
    assert evaluate_gates(job, profile, NOW, 30, set()) == "role"


def test_head_of_level_excluded() -> None:
    profile = make_profile()
    job = make_job(
        title="Head of Engineering Tech Lead",
        title_normalized="head of engineering tech lead",
    )
    assert evaluate_gates(job, profile, NOW, 30, set()) == "excluded_level"


def test_too_old_after_max_age_days() -> None:
    profile = make_profile()
    job = make_job(posted_at=NOW - timedelta(days=31))
    assert evaluate_gates(job, profile, NOW, 30, set()) == "too_old"


def test_already_sent_excluded_with_reason() -> None:
    profile = make_profile()
    job = make_job(id=7)
    assert evaluate_gates(job, profile, NOW, 30, {7}) == "already_sent"


def test_gate_order_reports_first_failure() -> None:
    profile = make_profile()
    job = make_job(
        id=7,
        title="Java Tech Lead",
        title_normalized="java tech lead",
        regions=["United States"],
        posted_at=NOW - timedelta(days=40),
    )
    assert evaluate_gates(job, profile, NOW, 30, {7}) == "region"
