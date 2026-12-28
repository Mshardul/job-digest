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

    def __init__(
        self,
        jobs: list[Job] | None = None,
        error: Exception | None = None,
        failed_queries: int = 0,
    ):
        self.jobs = jobs or []
        self.error = error
        self.failed_queries = failed_queries
        self.queries: list[str] = []
        self._returned = False

    def fetch(self, queries: list[str], max_pages: int) -> Iterable[Job]:
        self.queries.extend(queries)
        if self.error:
            raise self.error
        if self._returned:
            return []
        self._returned = True
        return list(self.jobs)

    def fetch_with_stats(
        self,
        queries: list[str],
        max_pages: int,
        on_page: object | None = None,
    ) -> tuple[list[Job], object]:
        from job_digest.sources.himalayas import SourceStats

        self.queries.extend(queries)
        if self.error and not self.jobs:
            raise self.error
        jobs = [] if self._returned else list(self.jobs)
        self._returned = True
        if on_page is not None and jobs:
            query_name = queries[0] if queries else ""
            try:
                on_page(query_name, jobs)  # type: ignore[operator]
            except TypeError:
                on_page(jobs)  # type: ignore[operator]
        if self.error:
            raise self.error
        return jobs, SourceStats(jobs=len(jobs), failed_queries=self.failed_queries)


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
    db = SQLAlchemyStore(Settings.from_env(), migrate=True)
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
    fetch: bool = True,
    send: bool = True,
) -> tuple[object, FakeNotifier | None]:
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml(enabled_b=enabled_b))
    profiles = load_profiles()
    if profiles_filter is not None:
        profiles = [p for p in profiles if p.id in profiles_filter]
    fake_notifier: FakeNotifier | None
    if send:
        fake_notifier = notifier if notifier is not None else FakeNotifier()
    else:
        fake_notifier = None
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        sources or [FakeSource([_job()])],
        renderer or CompactRenderer(),
        fake_notifier,
        NOW,
        "digest@example.test",
        fetch=fetch,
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


def test_himalayas_queries_come_from_evaluated_profiles(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeSource([_job()])
    _run(store, monkeypatch, sources=[source], enabled_b=False)
    assert "backend engineer" in source.queries
    assert "tech lead" in source.queries
    assert "python" not in source.queries
    assert "Tech Lead" not in source.queries
    assert "Python Tech Lead|country=India" in source.queries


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


def test_preview_evaluates_stored_jobs_without_fetching(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.upsert_jobs([_job()])
    source = FakeSource(error=RuntimeError("should not fetch"))
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [source],
        CompactRenderer(),
        None,
        NOW,
        "digest@example.test",
        fetch=False,
    )
    assert source.queries == []
    assert all(result.preview is not None for result in summary.per_profile.values())
    assert any(result.selected == 1 for result in summary.per_profile.values())


def test_second_preview_keeps_matched_skills(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch, send=False)
    summary, _ = _run(store, monkeypatch, send=False, fetch=False)
    preview = summary.per_profile["backend-lead"].preview
    assert preview is not None
    assert "Python" in preview.text


def test_fallback_evaluation_does_not_create_profile_links(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.upsert_jobs([_job()])
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [],
        CompactRenderer(),
        None,
        NOW,
        "digest@example.test",
        fetch=False,
    )
    job = store.get_job("himalayas", "job-1")
    assert job is not None and job.id is not None
    version, fingerprint = store.profile_job_match("me", "backend-lead", job.id)
    assert version is None and fingerprint is None


def test_sent_evaluation_without_history_is_not_resent(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)

    class HideHistory:
        def __init__(self, inner: SQLAlchemyStore) -> None:
            self._inner = inner

        def sent_job_ids(self, user_id: str, profile_id: str) -> set[int]:
            return set()

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

    hidden, notifier = _run(
        HideHistory(store),  # type: ignore[arg-type]
        monkeypatch,
        sources=[FakeSource([_job()])],
    )
    assert all(result.selected == 0 for result in hidden.per_profile.values())
    assert notifier is not None
    assert all("no matches today" in email.subject for _, email in notifier.sent)


def test_failed_query_marks_run_partial_and_sets_footer(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeSource([_job()], failed_queries=1)
    summary, notifier = _run(store, monkeypatch, sources=[source])
    assert summary.outcome == "partial"
    assert summary.funnel["fetch_complete"] == 0
    assert notifier is not None
    assert any(
        "Himalayas was unavailable today." in email.text for _, email in notifier.sent
    )


def test_preview_does_not_clear_incomplete_fetch(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from job_digest.cli import _previous_fetch_incomplete

    source = FakeSource([_job()], failed_queries=1)
    _run(store, monkeypatch, sources=[source], send=False)
    _run(store, monkeypatch, send=False, fetch=False)
    assert _previous_fetch_incomplete(store)


def test_preview_after_failed_fetch_keeps_source_footer(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeSource([_job()], failed_queries=1)
    _run(store, monkeypatch, sources=[source], send=False)
    summary, _ = _run(store, monkeypatch, send=False, fetch=False)
    preview = summary.per_profile["backend-lead"].preview
    assert preview is not None
    assert "Himalayas was unavailable today." in preview.text


def test_run_records_status_counts_and_finish_time(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)
    recent = list(store.get_recent_runs(1))
    assert recent
    finished = recent[0]
    assert finished.ended_at is not None
    assert finished.ended_at.tzinfo is not None
    assert finished.status_counts
    himalayas = finished.source_stats.get("himalayas", {})
    assert "failed_queries" in himalayas
    assert "http_statuses" in himalayas
    assert "duration_seconds" in himalayas
    assert "excluded_by_gate" in finished.funnel


def test_fetch_only_stores_jobs_and_does_not_send(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JOB_DIGEST_PROFILE", _profile_yaml())
    profiles = load_profiles()
    notifier = FakeNotifier()
    summary = run_pipeline(
        Settings.from_env(),
        profiles,
        store,
        [FakeSource([_job()])],
        CompactRenderer(),
        notifier,
        NOW,
        "digest@example.test",
        evaluate=False,
    )
    assert store.get_job("himalayas", "job-1") is not None
    assert notifier.sent == []
    assert summary.per_profile == {}


def test_wwr_jobs_reach_every_profile_and_duplicates_are_skipped(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def wwr_job(job_id: str, company: str) -> Job:
        return _job(job_id).model_copy(
            update={
                "source": "wwr",
                "company": company,
                "company_normalized": company.lower(),
            }
        )

    wwr = FakeSource([wwr_job("copy", "Northwind Labs"), wwr_job("new", "Acme")])
    wwr.name = "wwr"
    summary, notifier = _run(store, monkeypatch, sources=[FakeSource([_job()]), wwr])
    assert notifier is not None
    assert [result.selected for result in summary.per_profile.values()] == [2, 2]
    for _to, email in notifier.sent:
        assert email.text.count("Northwind Labs") == 1
        assert "via We Work Remotely" in email.text


def test_rescoring_keeps_a_sent_job_marked_sent(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)
    job = store.find_job("https://example.test/jobs/job-1")
    assert job is not None and job.id is not None
    before = store.get_evaluation("me", "backend-lead", job.id)
    assert before is not None and before.status == "sent"

    bumped = yaml.safe_load(_profile_yaml())
    for profile in bumped["profiles"]:
        profile["profile_version"] = 2
    monkeypatch.setattr(f"{__name__}._profile_yaml", lambda **_: yaml.safe_dump(bumped))
    _run(store, monkeypatch)

    after = store.get_evaluation("me", "backend-lead", job.id)
    assert after is not None
    assert (after.status, after.fit, after.score) == ("sent", before.fit, before.score)


class RepeatingSource(FakeSource):
    def fetch_with_stats(
        self,
        queries: list[str],
        max_pages: int,
        on_page: object | None = None,
    ) -> tuple[list[Job], object]:
        from job_digest.sources.himalayas import QueryStats, SourceStats

        assert callable(on_page)
        on_page("a", list(self.jobs))
        on_page("b", self.jobs[:1])
        stats = SourceStats(
            jobs=len(self.jobs) + 1,
            queries={
                "a": QueryStats(requests=1, job_ids=["x", "y"]),
                "b": QueryStats(requests=2, job_ids=["x"], failed=True),
            },
        )
        return list(self.jobs), stats


def test_new_counts_a_repeated_job_once(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = RepeatingSource([_job("x"), _job("y")])
    summary, _ = _run(store, monkeypatch, sources=[source])
    assert summary.funnel["fetched"] == 2
    assert summary.funnel["new"] == 2


def test_run_saves_per_query_stats(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch, sources=[RepeatingSource([_job("x"), _job("y")])])
    saved = next(iter(store.get_recent_runs(1))).source_stats["himalayas"]["queries"]
    assert saved["a"] == {"requests": 1, "ids": ["x", "y"], "failed": False}
    assert saved["b"] == {"requests": 2, "ids": ["x"], "failed": True}


def test_run_marks_copies(
    store: SQLAlchemyStore,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    wwr = FakeSource([_job("copy").model_copy(update={"source": "wwr"})])
    wwr.name = "wwr"
    with caplog.at_level("INFO", logger="job_digest.pipeline"):
        _run(store, monkeypatch, sources=[FakeSource([_job()]), wwr], send=False)
    original = store.get_job("himalayas", "job-1")
    copy = store.get_job("wwr", "copy")
    assert original is not None and copy is not None
    assert (original.duplicate_of, copy.duplicate_of) == (None, original.id)
    assert "marked duplicates: 1 changed" in caplog.text
    assert "Northwind" not in caplog.text
    assert "Tech Lead" not in caplog.text


def test_open_copy_is_sent_when_original_is_closed(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = _job("closed").model_copy(update={"regions": ["Spain"]})
    open_copy = _job("open").model_copy(update={"regions": ["India"]})
    summary, _ = _run(store, monkeypatch, sources=[FakeSource([closed, open_copy])])
    copy = store.get_job("himalayas", "open")
    assert copy is not None and copy.id is not None
    assert copy.duplicate_of is not None
    assert [result.selected for result in summary.per_profile.values()] == [1, 1]
    assert store.has_been_sent("me", "platform", copy.id)


def test_sent_copy_blocks_its_group(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(store, monkeypatch)
    later = FakeSource([_job("job-1"), _job("job-2")])
    summary, _ = _run(store, monkeypatch, sources=[later])
    assert [result.selected for result in summary.per_profile.values()] == [0, 0]


def _posted(job_id: str, days_ago: int) -> Job:
    return _job(job_id).model_copy(update={"posted_at": NOW - timedelta(days=days_ago)})


def test_repost_across_the_window_edge_is_not_resent(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    original, copy = _posted("a", 40), _posted("b", 11)
    _run(store, monkeypatch, sources=[FakeSource([original, copy])])
    summary, _ = _run(store, monkeypatch, sources=[FakeSource([_posted("c", 9)])])
    later = store.get_job("himalayas", "c")
    assert later is not None and later.duplicate_of is None
    assert [result.selected for result in summary.per_profile.values()] == [0, 0]


def test_one_email_never_holds_a_title_twice(
    store: SQLAlchemyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = [_posted("a", 40), _posted("b", 11), _posted("c", 9)]
    summary, _ = _run(store, monkeypatch, sources=[FakeSource(jobs)])
    assert [result.selected for result in summary.per_profile.values()] == [1, 1]
