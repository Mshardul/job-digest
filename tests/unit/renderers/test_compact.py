from __future__ import annotations

from datetime import UTC, datetime, timedelta

from job_digest.models.job import Job
from job_digest.renderers.compact import SOURCE_LABELS, CompactRenderer
from job_digest.storage.base import JobEvaluation

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)


def _job(**overrides: object) -> Job:
    data: dict[str, object] = {
        "id": 1,
        "source": "himalayas",
        "source_job_id": "job-1",
        "source_url": "https://example.test/jobs/1",
        "apply_url": "https://example.test/apply/1",
        "title": "Staff Backend Engineer",
        "title_normalized": "staff backend engineer",
        "company": "Acme",
        "company_normalized": "acme",
        "employment_type": "Full-time",
        "seniority": "Staff",
        "regions": ["Worldwide"],
        "pay_min": 150000,
        "pay_max": 180000,
        "currency": "USD",
        "pay_period": "year",
        "pay_raw": "$150-180k/yr",
        "posted_at": NOW - timedelta(days=1),
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "description": "Python",
        "tags": ["Python"],
    }
    data.update(overrides)
    return Job.model_validate(data)


def _evaluation(job_id: int = 1, score: int = 72) -> JobEvaluation:
    return JobEvaluation(
        user_id="me",
        profile_id="backend-lead",
        job_id=job_id,
        status="eligible_not_sent",
        fit=score,
        score=score,
        score_breakdown={},
        matched_skills=[{"name": "Python"}, {"name": "Go"}, {"name": "AWS"}],
        exclusion_reason=None,
        region_source="structured",
        profile_version=1,
        evaluated_at=NOW,
    )


def test_subject_with_jobs() -> None:
    email = CompactRenderer().render(
        "Backend Lead",
        [
            (_job(), _evaluation()),
            (_job(id=2), _evaluation(2)),
            (_job(id=3), _evaluation(3)),
        ],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert email.subject == "[Backend Lead] Job Digest — 3 jobs · 20 Dec"


def test_subject_empty_day() -> None:
    email = CompactRenderer().render(
        "Backend Lead",
        [],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert email.subject == "[Backend Lead] Job Digest — no matches today"
    assert "no matches today" in email.text.lower()


def test_job_lines_follow_spec_layout() -> None:
    email = CompactRenderer().render(
        "Backend Lead",
        [(_job(), _evaluation())],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert "Staff Backend Engineer" in email.text
    assert "Acme · 72" in email.text
    assert "Full-time · Staff · Worldwide" in email.text
    assert "1d ago" in email.text
    assert "via Himalayas" in email.text
    assert "Python, Go, AWS" in email.text
    assert 'href="https://example.test/apply/1"' in email.html


def test_thin_day_note_present_only_when_thin() -> None:
    thin = CompactRenderer().render(
        "Backend Lead",
        [(_job(), _evaluation())],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    full = CompactRenderer().render(
        "Backend Lead",
        [(_job(), _evaluation())],
        thin_day=False,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert "fewer than 10" in thin.text.lower() or "thin" in thin.text.lower()
    assert "fewer than 10" not in full.text.lower()
    assert "thin" not in full.text.lower()


def test_source_failure_footer() -> None:
    email = CompactRenderer().render(
        "Backend Lead",
        [(_job(), _evaluation())],
        thin_day=True,
        source_failures=["Himalayas"],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert "Himalayas was unavailable today." in email.text


def test_html_escapes_title_and_company() -> None:
    job = _job(title="Staff <script>alert(1)</script>", company='A&B "Co"')
    email = CompactRenderer().render(
        "Backend Lead",
        [(job, _evaluation())],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert "<script>" not in email.html
    assert "&lt;script&gt;" in email.html
    assert "A&amp;B" in email.html


def test_non_http_apply_url_rendered_as_plain_text() -> None:
    job = _job(apply_url="javascript:alert(1)")
    email = CompactRenderer().render(
        "Backend Lead",
        [(job, _evaluation())],
        thin_day=True,
        source_failures=[],
        timezone="Europe/Berlin",
        now=NOW,
    )
    assert "javascript:alert(1)" in email.html
    assert 'href="javascript:alert(1)"' not in email.html


def test_age_label_uses_utc_days() -> None:
    job = _job(posted_at=NOW - timedelta(days=3))
    email = CompactRenderer().render(
        "Backend Lead",
        [(job, _evaluation())],
        thin_day=True,
        source_failures=[],
        timezone="Pacific/Auckland",
        now=NOW,
    )
    assert "3d ago" in email.text


def test_remoteok_is_credited_as_its_terms_name_it() -> None:
    assert SOURCE_LABELS["remoteok"] == "Remote OK"
