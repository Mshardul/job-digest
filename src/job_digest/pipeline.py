"""Daily digest pipeline."""

from __future__ import annotations

import inspect
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from job_digest.config.profile import Profile
from job_digest.config.settings import Settings, SourceSettings
from job_digest.models.job import Job
from job_digest.processing.dedupe import one_per_group
from job_digest.processing.duplicates import changed_marks
from job_digest.processing.fingerprint import job_fingerprint
from job_digest.processing.gates import evaluate_gates
from job_digest.processing.queries import himalayas_queries, union_queries
from job_digest.processing.regions import resolve_regions
from job_digest.processing.scoring import ScoreResult, SkillMatch, score_job
from job_digest.processing.selection import select_jobs
from job_digest.renderers.base import Renderer
from job_digest.renderers.message import RenderedEmail
from job_digest.sources.base import Source
from job_digest.sources.himalayas import SourceStats
from job_digest.storage.base import JobEvaluation, JobStoreFailure, SentRecord, Storage

logger = logging.getLogger(__name__)

Funnel = dict[str, Any]


def _inc(funnel: Funnel, key: str, amount: int = 1) -> None:
    funnel[key] = int(funnel.get(key, 0)) + amount


@dataclass
class ProfileResult:
    selected: int
    sent: bool
    error: str | None
    preview: RenderedEmail | None


@dataclass
class RunSummary:
    outcome: Literal["ok", "partial", "failed"]
    per_profile: dict[str, ProfileResult]
    source_stats: dict[str, SourceStats]
    funnel: dict[str, Any] = field(default_factory=dict)
    store_failures: list[JobStoreFailure] = field(default_factory=list)


def _source_stats(source: Source, jobs: list[Job], failed: bool) -> SourceStats:
    fetch_with_stats = getattr(source, "fetch_with_stats", None)
    if callable(fetch_with_stats):
        return SourceStats(jobs=len(jobs), failed_queries=1 if failed else 0)
    return SourceStats(
        requests=0,
        jobs=len(jobs),
        failed_queries=1 if failed else 0,
        http_statuses={},
    )


def _evaluation(
    profile: Profile,
    job: Job,
    now: datetime,
    *,
    status: str,
    score: ScoreResult | None,
    reason: str | None,
    region_source: str,
) -> JobEvaluation:
    assert job.id is not None
    fit = score.fit if score else 0
    total = score.score if score else 0
    breakdown = score.breakdown if score else {}
    skills = (
        [
            {"name": item.name, "location": item.location, "factor": item.factor}
            for item in score.skills
        ]
        if score
        else []
    )
    return JobEvaluation(
        user_id=profile.user_id,
        profile_id=profile.id,
        job_id=job.id,
        status=status,  # type: ignore[arg-type]
        fit=fit,
        score=total,
        score_breakdown=breakdown,
        matched_skills=skills,
        exclusion_reason=reason,
        region_source=region_source,
        profile_version=profile.profile_version,
        evaluated_at=now,
    )


def run_pipeline(
    settings: Settings,
    profiles: list[Profile],
    storage: Storage,
    sources: list[Source],
    renderer: Renderer,
    notifier: Any,
    now: datetime,
    notify_to: str,
    *,
    fetch: bool = True,
    evaluate: bool = True,
) -> RunSummary:
    fetched: list[Job] = []
    source_stats: dict[str, SourceStats] = {}
    source_failures: list[str] = []
    failed_sources = 0
    fetch_incomplete = False
    store_failures: list[JobStoreFailure] = []
    stored_count = 0
    known_before = 0
    new_keys: set[tuple[str, str]] = set()
    run = storage.start_run()
    known_at_start = {
        source.name: storage.known_source_job_ids(source.name) for source in sources
    }

    def store_page(page_jobs: list[Job]) -> None:
        nonlocal stored_count, known_before
        if not page_jobs:
            return
        known_ids = known_at_start.get(page_jobs[0].source, set())
        known_before += sum(1 for job in page_jobs if job.source_job_id in known_ids)
        result = storage.upsert_jobs(page_jobs)
        failed = {(item.source, item.source_job_id) for item in result.failures}
        new_keys.update(
            (job.source, job.source_job_id)
            for job in page_jobs
            if job.source_job_id not in known_ids
            and (job.source, job.source_job_id) not in failed
        )
        stored_count += result.stored
        store_failures.extend(result.failures)
        logger.info(
            "stored page: %s kept, %s failed",
            result.stored,
            len(result.failures),
        )

    fetch_sources = sources if fetch else []
    for source in fetch_sources:
        source_settings = settings.sources.get(source.name)
        queries, query_profiles = _query_plan(source.name, source_settings, profiles)
        logger.info(
            "fetching %s: %s queries, max %s pages",
            source.name,
            len(queries),
            settings.max_pages_per_query,
        )
        source_jobs: list[Job] = []
        combined = SourceStats()
        started = datetime.now(UTC)
        store_lock = threading.Lock()
        page_stored = False
        try:

            def on_page(
                query_name: str,
                page_jobs: list[Job],
                lock: threading.Lock = store_lock,
                collected: list[Job] = source_jobs,
                owners: dict[str, list[Profile]] = query_profiles,
            ) -> None:
                nonlocal page_stored
                with lock:
                    page_stored = True
                    fetched.extend(page_jobs)
                    collected.extend(page_jobs)
                    store_page(page_jobs)
                    _link_page(
                        storage,
                        profiles,
                        owners,
                        query_name,
                        page_jobs,
                        now,
                    )

            fetch_with_stats = getattr(source, "fetch_with_stats", None)
            if callable(fetch_with_stats):
                jobs, stats = _fetch_source(
                    fetch_with_stats,
                    queries,
                    settings.max_pages_per_query,
                    on_page,
                )
            else:
                jobs = list(source.fetch(queries, settings.max_pages_per_query))
                stats = _source_stats(source, jobs, False)
            if not page_stored:
                fetched.extend(jobs)
                source_jobs.extend(jobs)
                store_page(jobs)
                for query in queries:
                    _link_page(
                        storage,
                        profiles,
                        query_profiles,
                        query,
                        jobs,
                        now,
                    )
            combined.requests += stats.requests
            combined.jobs += stats.jobs
            combined.failed_queries += stats.failed_queries
            combined.queries.update(stats.queries)
            for status, count in stats.http_statuses.items():
                combined.http_statuses[status] = (
                    combined.http_statuses.get(status, 0) + count
                )
            combined.duration_seconds = (datetime.now(UTC) - started).total_seconds()
            source_stats[source.name] = combined
            logger.info("%s: %s fetched", source.name, len(source_jobs))
            if combined.failed_queries:
                fetch_incomplete = True
                if source.name not in source_failures:
                    source_failures.append(source.name)
        except Exception:
            failed_sources += 1
            fetch_incomplete = True
            source_failures.append(source.name)
            source_stats[source.name] = _source_stats(source, [], True)
            logger.info("%s: fetch failed", source.name)

    if not fetch:
        source_failures.extend(_failures_from_latest_fetch(storage))

    logger.info(
        "stored jobs: %s kept, %s seen, %s failed",
        stored_count,
        known_before,
        len(store_failures),
    )

    # On every run, so a send without a fetch never reads unmarked rows.
    marks = changed_marks(
        storage.duplicate_rows(), timedelta(days=settings.max_age_days)
    )
    storage.set_duplicate_of(marks)
    logger.info("marked duplicates: %s changed", len(marks))

    funnel = {
        "fetched": len({(job.source, job.source_job_id) for job in fetched}),
        "new": len(new_keys),
        "excluded": 0,
        "scored": 0,
        "below_min_fit": 0,
        "selected": 0,
        "sent": 0,
        "store_failed": len(store_failures),
        "did_fetch": int(fetch),
        "excluded_by_gate": {},
    }
    status_counts: dict[str, int] = {}
    if fetch:
        funnel["fetch_complete"] = int(failed_sources == 0 and not fetch_incomplete)
    per_profile: dict[str, ProfileResult] = {}
    send_failed = False
    profile_failed = False
    since = now - timedelta(days=settings.max_age_days)
    region_cache: dict[int, tuple[list[str], str]] = {}

    if evaluate:
        logger.info("evaluating %s profiles", len(profiles))
    evaluate_profiles = profiles if evaluate else []
    for index, profile in enumerate(evaluate_profiles, start=1):
        try:
            logger.info("evaluating profile %s/%s", index, len(evaluate_profiles))
            sent_ids = storage.sent_job_ids(profile.user_id, profile.id)
            candidates = list(
                storage.get_jobs_for_evaluation(
                    profile.user_id,
                    profile.id,
                    since,
                )
            )
            logger.info(
                "profile %s/%s: %s candidates",
                index,
                len(profiles),
                len(candidates),
            )
            scored: list[tuple[Job, ScoreResult]] = []
            evaluations: list[JobEvaluation] = []
            fingerprint_updates: list[tuple[int, int, str, datetime]] = []
            excluded_here = 0
            scored_here = 0
            candidate_ids = [job.id for job in candidates if job.id is not None]
            matches = storage.profile_job_matches(
                profile.user_id, profile.id, candidate_ids
            )
            stored_evaluations = storage.get_evaluations(
                profile.user_id, profile.id, candidate_ids
            )
            sent_ids |= {
                job_id
                for job_id, evaluation in stored_evaluations.items()
                if evaluation.status == "sent"
            }
            for offset, job in enumerate(candidates, start=1):
                if job.id is not None and job.id in region_cache:
                    _regions, region_source = region_cache[job.id]
                else:
                    _regions, region_source = resolve_regions(job)
                    if job.id is not None:
                        region_cache[job.id] = (_regions, region_source)
                fingerprint = job_fingerprint(job)
                reused = _reuse_evaluation(
                    profile, job, fingerprint, matches, stored_evaluations
                )
                if reused is not None:
                    if job.id is not None and job.id in sent_ids:
                        _inc(funnel, "excluded")
                        excluded_here += 1
                    elif reused.status == "excluded":
                        _inc(funnel, "excluded")
                        excluded_here += 1
                    else:
                        _inc(funnel, "scored")
                        scored_here += 1
                        if reused.fit < profile.min_fit:
                            _inc(funnel, "below_min_fit")
                        scored.append((job, _score_from_evaluation(reused)))
                    continue
                reason = evaluate_gates(
                    job,
                    profile,
                    now,
                    settings.max_age_days,
                    sent_ids,
                    regions=_regions,
                )
                if reason:
                    _inc(funnel, "excluded")
                    excluded_here += 1
                    by_gate = funnel["excluded_by_gate"]
                    if isinstance(by_gate, dict):
                        by_gate[reason] = int(by_gate.get(reason, 0)) + 1
                    # A sent job keeps the status and score it was sent with.
                    if job.id not in sent_ids:
                        status_counts["excluded"] = status_counts.get("excluded", 0) + 1
                        evaluations.append(
                            _evaluation(
                                profile,
                                job,
                                now,
                                status="excluded",
                                score=None,
                                reason=reason,
                                region_source=region_source,
                            )
                        )
                else:
                    result = score_job(job, profile)
                    _inc(funnel, "scored")
                    scored_here += 1
                    if result.fit < profile.min_fit:
                        _inc(funnel, "below_min_fit")
                    status_counts["eligible_not_sent"] = (
                        status_counts.get("eligible_not_sent", 0) + 1
                    )
                    scored.append((job, result))
                    evaluations.append(
                        _evaluation(
                            profile,
                            job,
                            now,
                            status="eligible_not_sent",
                            score=result,
                            reason=None,
                            region_source=region_source,
                        )
                    )
                if job.id is not None and job.id in matches:
                    fingerprint_updates.append(
                        (
                            job.id,
                            profile.profile_version,
                            fingerprint,
                            now,
                        )
                    )
                if offset % 100 == 0 or offset == len(candidates):
                    logger.info(
                        "profile %s/%s: evaluated %s/%s",
                        index,
                        len(profiles),
                        offset,
                        len(candidates),
                    )
            logger.info(
                "profile %s/%s: %s excluded, %s scored",
                index,
                len(profiles),
                excluded_here,
                scored_here,
            )
            logger.info(
                "profile %s/%s: writing %s evaluations",
                index,
                len(profiles),
                len(evaluations),
            )
            storage.upsert_evaluations(evaluations)
            storage.mark_profile_jobs_evaluated(
                profile.user_id, profile.id, fingerprint_updates
            )
            logger.info(
                "profile %s/%s: wrote %s evaluations",
                index,
                len(profiles),
                len(evaluations),
            )
            selected, thin_day = select_jobs(
                one_per_group(
                    scored,
                    storage.sent_group_ids(profile.user_id, profile.id),
                    storage.sent_titles_since(profile.user_id, profile.id, since),
                    profile.min_fit,
                    recent_after=now - timedelta(days=settings.recent_days),
                ),
                profile,
                now,
                settings.recent_days,
                settings.top_n,
            )
            _inc(funnel, "selected", len(selected))
            selected_evals = []
            for job, result in selected:
                _regions, region_source = resolve_regions(job)
                selected_evals.append(
                    (
                        job,
                        _evaluation(
                            profile,
                            job,
                            now,
                            status="eligible_not_sent",
                            score=result,
                            reason=None,
                            region_source=region_source,
                        ),
                    )
                )
            email = renderer.render(
                profile.name,
                selected_evals,
                thin_day,
                source_failures,
                profile.timezone,
                now,
            )
            sent = False
            if notifier is not None:
                notifier.send(notify_to, email)
                sent_records = []
                sent_evals = []
                for job, evaluation in selected_evals:
                    evaluation.status = "sent"
                    sent_evals.append(evaluation)
                    assert job.id is not None
                    sent_records.append(
                        SentRecord(
                            user_id=profile.user_id,
                            profile_id=profile.id,
                            job_id=job.id,
                            sent_at=now,
                            run_id=run.id or 0,
                        )
                    )
                storage.add_sent_many(sent_records)
                storage.upsert_evaluations(sent_evals)
                sent = True
                _inc(funnel, "sent", len(selected))
                status_counts["sent"] = status_counts.get("sent", 0) + len(selected)
                status_counts["eligible_not_sent"] = max(
                    0,
                    status_counts.get("eligible_not_sent", 0) - len(selected),
                )
            per_profile[profile.id] = ProfileResult(
                selected=len(selected),
                sent=sent,
                error=None,
                preview=email,
            )
            logger.info("profile processed: selected %s", len(selected))
        except Exception as exc:
            profile_failed = True
            if notifier is not None:
                send_failed = True
            per_profile[profile.id] = ProfileResult(
                selected=0,
                sent=False,
                error=exc.__class__.__name__,
                preview=None,
            )
            logger.info("profile failed")

    if fetch_sources and failed_sources == len(fetch_sources):
        outcome: Literal["ok", "partial", "failed"] = "failed"
    elif send_failed:
        outcome = "failed"
    elif failed_sources or profile_failed or store_failures or fetch_incomplete:
        outcome = "partial"
    else:
        outcome = "ok"

    run.ended_at = datetime.now(UTC)
    run.outcome = outcome
    run.source_stats = {
        name: {
            "requests": stats.requests,
            "jobs": stats.jobs,
            "failed_queries": stats.failed_queries,
            "http_statuses": dict(stats.http_statuses),
            "duration_seconds": stats.duration_seconds,
            "queries": _saved_queries(stats),
        }
        for name, stats in source_stats.items()
    }
    run.funnel = dict(funnel)
    run.status_counts = dict(status_counts)
    storage.finish_run(run)

    return RunSummary(
        outcome=outcome,
        per_profile=per_profile,
        source_stats=source_stats,
        funnel=funnel,
        store_failures=store_failures,
    )


def _query_plan(
    source_name: str,
    source_settings: SourceSettings | None,
    profiles: list[Profile],
) -> tuple[list[str], dict[str, list[Profile]]]:
    common = list(source_settings.queries) if source_settings else []
    per_profile = [
        (
            profile,
            himalayas_queries(profile, common)
            if source_name == "himalayas"
            else common,
        )
        for profile in profiles
    ]
    queries = (
        union_queries([query_list for _profile, query_list in per_profile])
        if source_name == "himalayas"
        else common
    )
    grouped: dict[str, list[Profile]] = {}
    for profile, query_list in per_profile:
        for query in query_list:
            grouped.setdefault(query.casefold(), []).append(profile)
    return queries, grouped


def _link_page(
    storage: Storage,
    profiles: list[Profile],
    query_profiles: dict[str, list[Profile]],
    query: str,
    page_jobs: list[Job],
    seen_at: datetime,
) -> None:
    if not page_jobs:
        return
    ids = storage.job_ids_by_source_ids(
        page_jobs[0].source,
        [job.source_job_id for job in page_jobs],
    )
    job_ids = list(ids.values())
    owners = query_profiles.get(query.casefold(), profiles)
    for profile in owners:
        storage.link_profile_jobs(profile.user_id, profile.id, job_ids, seen_at)


def _reuse_evaluation(
    profile: Profile,
    job: Job,
    fingerprint: str,
    matches: dict[int, tuple[int | None, str | None]],
    stored_evaluations: dict[int, JobEvaluation],
) -> JobEvaluation | None:
    if job.id is None:
        return None
    version, stored_fingerprint = matches.get(job.id, (None, None))
    if version != profile.profile_version or stored_fingerprint != fingerprint:
        return None
    return stored_evaluations.get(job.id)


def _score_from_evaluation(evaluation: JobEvaluation) -> ScoreResult:
    skills: list[SkillMatch] = []
    for item in evaluation.matched_skills:
        location = item.get("location", "description")
        if location not in {"title_tags", "description", "nice_to_have"}:
            location = "description"
        skills.append(
            SkillMatch(
                name=str(item.get("name", "")),
                location=location,
                factor=float(item.get("factor", 0)),
            )
        )
    return ScoreResult(
        role_points=0,
        matched_tier=None,
        skills=skills,
        fit=evaluation.fit,
        score=evaluation.score,
        breakdown=evaluation.score_breakdown,
    )


def _saved_queries(stats: SourceStats) -> dict[str, dict[str, object]]:
    return {
        name: {
            "requests": query.requests,
            "ids": list(query.job_ids),
            "failed": query.failed,
        }
        for name, query in stats.queries.items()
    }


def latest_fetch_run(storage: Storage) -> Any:
    for item in storage.get_recent_runs(20):
        if item.outcome == "running":
            continue
        if item.funnel.get("did_fetch") == 1:
            return item
        if "did_fetch" not in item.funnel and item.funnel.get("fetch_complete") == 0:
            return item
    return None


def _failures_from_latest_fetch(storage: Storage) -> list[str]:
    prior = latest_fetch_run(storage)
    if prior is None:
        return []
    failed: list[str] = []
    for name, stats in prior.source_stats.items():
        if isinstance(stats, dict) and int(stats.get("failed_queries") or 0) > 0:
            failed.append(name)
    if prior.outcome == "failed" and not failed:
        failed.extend(prior.source_stats)
    return failed


def _fetch_source(
    fetch_with_stats: Callable[..., tuple[list[Job], SourceStats]],
    queries: list[str],
    max_pages: int,
    on_page: Callable[..., None],
) -> tuple[list[Job], SourceStats]:
    parameters = inspect.signature(fetch_with_stats).parameters
    if "on_page" in parameters:
        return fetch_with_stats(queries, max_pages, on_page=on_page)
    return fetch_with_stats(queries, max_pages)
