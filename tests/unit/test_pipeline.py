from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

import pytest
import yaml

from job_digest.config.profile import load_profiles
from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.pipeline import run_pipeline
from job_digest.renderers.compact import CompactRenderer
from job_digest.renderers.message import RenderedEmail
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)


def _profile_yaml(*, enabled_b: bool = True) -> str:
    data = {
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Worldwide", "India"],
        "min_fit": 45,
        "profiles": [
            {
                "id": "backend-lead",
                "name": "Backend Lead",
                "profile_version": 1,
                "enabled": True,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
                "skills_saturation": 10,
            },
            {
                "id": "platform",
                "name": "Platform",
                "profile_version": 1,
                "enabled": enabled_b,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
                "skills_saturation": 10,
            },
        ],
    }
    return yaml.safe_dump(data)


def _job(job_id: str = "job-1") -> Job:
    return Job(
        source="himalayas",
        source_job_id=job_id,
        source_url=f"https://example.test/jobs/{job_id}",
        apply_url=f"https://example.test/apply/{job_id}",
        title="Tech Lead",
        title_normalized="tech lead",
        company="Northwind Labs",
        company_normalized="northwind labs",
        employment_type="Full Time",
        seniority="Senior",
        regions=["Worldwide"],
        posted_at=NOW - timedelta(days=1),
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="Python services",
        tags=["Python"],
    )


class FakeSource:
    name = "himalayas"
    complete_feed = False

    def __init__(self, jobs: list[Job] | None = None, error: Exception | None = None):
        self.jobs = jobs or []
        self.error = error

    def fetch(self, queries: list[str], max_pages: int) -> Iterable[Job]:
        if self.error:
            raise self.error
        return list(self.jobs)

    def fetch_with_stats(
        self,
        queries: list[str],
        max_pages: int,
        on_page: object | None = None,
    ) -> tuple[list[Job], object]:
        from job_digest.sources.himalayas import SourceStats

        if self.error and not self.jobs:
            raise self.error
        if on_page is not None:
            on_page(list(self.jobs))  # type: ignore[operator]
        if self.error:
            raise self.error
        return list(self.jobs), SourceStats(jobs=len(self.jobs))


class FakeNotifier:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.sent: list[tuple[str, RenderedEmail]] = []

    def send(self, to: str, email: RenderedEmail) -> None:
        if self.error:
            raise self.error
        self.sent.append((to, email))


class BoomRenderer(CompactRenderer):
    def render(
        self, profile_name: str, *args: object, **kwargs: object
    ) -> RenderedEmail:
        if profile_name == "Backend Lead":
            raise RuntimeError("render failed")
        return super().render(profile_name, *args, **kwargs)  # type: ignore[arg-type]


@pytest.fixture
def store() -> SQLAlchemyStore:
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{handle.name}"
    db = SQLAlchemyStore(Settings.from_env())
    yield db
    db.close()
    os.unlink(handle.name)


def _run(
    store: SQLAlchemyStore,
    monkeypatch: pytest.MonkeyPatch,
    *,
    sources: list[FakeSource] | None = None,
    notifier: FakeNotifier | None = None,
    renderer: CompactRenderer | None = None,
    enabled_b: bool = True,
    profiles_filter: list[str] | None = None,
) -> tuple[object, FakeNotifier]:
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml(enabled_b=enabled_b))
    profiles = load_profiles()
    if profiles_filter is not None:
        profiles = [p for p in profiles if p.id in profiles_filter]
    fake_notifier = notifier if notifier is not None else FakeNotifier()
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        sources or [FakeSource([_job()])],
        renderer or CompactRenderer(),
        fake_notifier,
        NOW,
        "digest@example.test",
    )
    return summary, fake_notifier


def test_second_run_sends_no_repeats(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, notifier = _run(store, monkeypatch)
    assert first.outcome == "ok"
    assert len(notifier.sent) == 2
    second, notifier2 = _run(store, monkeypatch, notifier=FakeNotifier())
    assert all(result.selected == 0 for result in second.per_profile.values())
    assert all("no matches today" in email.subject for _, email in notifier2.sent)


def test_failed_send_marks_nothing_sent(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, _ = _run(
        store, monkeypatch, notifier=FakeNotifier(error=RuntimeError("smtp"))
    )
    assert summary.outcome == "failed"
    retry, notifier = _run(store, monkeypatch, notifier=FakeNotifier())
    assert retry.outcome == "ok"
    assert any(result.selected == 1 for result in retry.per_profile.values())
    assert notifier.sent


def test_profiles_have_independent_sent_history(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)
    job = store.get_job("himalayas", "job-1")
    assert job is not None and job.id is not None
    assert store.has_been_sent("me", "backend-lead", job.id)
    assert store.has_been_sent("me", "platform", job.id)


def test_one_profile_error_does_not_stop_others(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, notifier = _run(store, monkeypatch, renderer=BoomRenderer())
    assert summary.per_profile["backend-lead"].error
    assert summary.per_profile["platform"].sent
    assert len(notifier.sent) == 1
    assert summary.outcome in {"partial", "failed"}


def test_all_sources_failed_gives_failed_outcome(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, _ = _run(
        store,
        monkeypatch,
        sources=[FakeSource(error=RuntimeError("down"))],
    )
    assert summary.outcome == "failed"


def test_source_failure_footer_passed_to_renderer(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, notifier = _run(
        store,
        monkeypatch,
        sources=[
            FakeSource(error=RuntimeError("down")),
            FakeSource([_job("job-2")]),
        ],
    )
    assert summary.outcome == "partial"
    assert any("unavailable" in email.text.lower() for _, email in notifier.sent)


def test_empty_day_still_sends_no_matches_email(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, notifier = _run(store, monkeypatch, sources=[FakeSource([])])
    assert summary.outcome == "ok"
    assert notifier.sent
    assert all("no matches today" in email.subject for _, email in notifier.sent)


def test_only_enabled_profiles_sent_by_run(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, notifier = _run(
        store, monkeypatch, enabled_b=False, profiles_filter=["backend-lead"]
    )
    assert "platform" not in summary.per_profile
    assert len(notifier.sent) == 1


def test_page_is_stored_before_later_fetch_failure(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeSource([_job("kept")], error=RuntimeError("page 2 failed"))
    summary, _ = _run(store, monkeypatch, sources=[source])
    saved = store.get_job("himalayas", "kept")
    assert saved is not None
    assert summary.outcome == "failed"


def test_store_failure_keeps_other_jobs_and_is_reported(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    class RejectOneStore:
        def __init__(self, inner: SQLAlchemyStore) -> None:
            self._inner = inner

        def upsert_jobs(self, jobs: Iterable[Job]) -> object:
            jobs = list(jobs)
            kept = [job for job in jobs if job.source_job_id != "bad-row"]
            result = self._inner.upsert_jobs(kept)
            from job_digest.storage.base import JobStoreFailure, UpsertJobsResult

            failures = [
                JobStoreFailure(
                    source="himalayas",
                    source_job_id="bad-row",
                    reason="DataError",
                )
            ]
            stored = result.stored if hasattr(result, "stored") else len(kept)
            return UpsertJobsResult(stored=stored, failures=failures)

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        RejectOneStore(store),  # type: ignore[arg-type]
        [FakeSource([_job("good-row"), _job("bad-row")])],
        CompactRenderer(),
        FakeNotifier(),
        NOW,
        "digest@example.test",
    )
    assert store.get_job("himalayas", "good-row") is not None
    assert store.get_job("himalayas", "bad-row") is None
    assert summary.outcome == "partial"
    assert len(summary.store_failures) == 1
    assert summary.store_failures[0].source_job_id == "bad-row"


def test_dry_run_sends_nothing_and_returns_previews(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [FakeSource([_job()])],
        CompactRenderer(),
        None,
        NOW,
        "digest@example.test",
    )
    assert all(result.preview is not None for result in summary.per_profile.values())
    assert all(not result.sent for result in summary.per_profile.values())
