"""Daily digest pipeline."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from job_digest.config.profile import Profile
from job_digest.config.settings import Settings
from job_digest.models.job import Job
from job_digest.processing.gates import evaluate_gates
from job_digest.processing.regions import resolve_regions
from job_digest.processing.scoring import ScoreResult, score_job
from job_digest.processing.selection import select_jobs
from job_digest.renderers.base import Renderer
from job_digest.renderers.message import RenderedEmail
from job_digest.sources.base import Source
from job_digest.sources.himalayas import SourceStats
from job_digest.storage.base import JobEvaluation, JobStoreFailure, SentRecord, Storage

logger = logging.getLogger(__name__)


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
    funnel: dict[str, int] = field(default_factory=dict)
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
) -> RunSummary:
    fetched: list[Job] = []
    source_stats: dict[str, SourceStats] = {}
    source_failures: list[str] = []
    failed_sources = 0
    store_failures: list[JobStoreFailure] = []
    stored_count = 0
    known_before = 0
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
        stored_count += result.stored
        store_failures.extend(result.failures)
        logger.info(
            "stored page: %s kept, %s failed",
            result.stored,
            len(result.failures),
        )

    for source in sources:
        source_settings = settings.sources.get(source.name)
        queries = source_settings.queries if source_settings else []
        logger.info(
            "fetching %s: %s queries, max %s pages",
            source.name,
            len(queries),
            settings.max_pages_per_query,
        )
        page_stored = False

        def on_page(page_jobs: list[Job]) -> None:
            nonlocal page_stored
            page_stored = True
            fetched.extend(page_jobs)
            store_page(page_jobs)

        try:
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
                store_page(jobs)
            source_stats[source.name] = stats
            logger.info("%s: %s fetched", source.name, len(jobs))
        except Exception:
            failed_sources += 1
            source_failures.append(source.name)
            source_stats[source.name] = _source_stats(source, [], True)
            logger.info("%s: fetch failed", source.name)

    logger.info(
        "stored jobs: %s kept, %s seen, %s failed",
        stored_count,
        known_before,
        len(store_failures),
    )

    funnel = {
        "fetched": len(fetched),
        "new": max(0, stored_count - known_before),
        "excluded": 0,
        "scored": 0,
        "below_min_fit": 0,
        "selected": 0,
        "sent": 0,
        "store_failed": len(store_failures),
        "fetch_complete": int(failed_sources == 0),
    }
    per_profile: dict[str, ProfileResult] = {}
    send_failed = False
    profile_failed = False
    since = now - timedelta(days=settings.max_age_days)

    logger.info("evaluating %s profiles", len(profiles))
    for profile in profiles:
        try:
            sent_ids = storage.sent_job_ids(profile.user_id, profile.id)
            candidates = list(
                storage.get_jobs_for_evaluation(
                    profile.user_id,
                    profile.id,
                    since,
                    settings.max_age_days,
                )
            )
            scored: list[tuple[Job, ScoreResult]] = []
            evaluations: list[JobEvaluation] = []
            for job in candidates:
                _regions, region_source = resolve_regions(job)
                reason = evaluate_gates(
                    job, profile, now, settings.max_age_days, sent_ids
                )
                if reason:
                    funnel["excluded"] += 1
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
                    continue
                result = score_job(job, profile)
                funnel["scored"] += 1
                if result.fit < profile.min_fit:
                    funnel["below_min_fit"] += 1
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
            storage.upsert_evaluations(evaluations)
            selected, thin_day = select_jobs(
                scored,
                profile,
                now,
                settings.recent_days,
                settings.top_n,
            )
            funnel["selected"] += len(selected)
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
                            run_id=0,
                        )
                    )
                storage.upsert_evaluations(sent_evals)
                for record in sent_records:
                    storage.add_sent(record)
                sent = True
                funnel["sent"] += len(selected)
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

    if sources and failed_sources == len(sources):
        outcome: Literal["ok", "partial", "failed"] = "failed"
    elif send_failed:
        outcome = "failed"
    elif failed_sources or profile_failed or store_failures:
        outcome = "partial"
    else:
        outcome = "ok"

    run.ended_at = now
    run.outcome = outcome
    run.source_stats = {
        name: {
            "requests": stats.requests,
            "jobs": stats.jobs,
            "failed_queries": stats.failed_queries,
        }
        for name, stats in source_stats.items()
    }
    run.funnel = dict(funnel)
    storage.finish_run(run)

    return RunSummary(
        outcome=outcome,
        per_profile=per_profile,
        source_stats=source_stats,
        funnel=funnel,
        store_failures=store_failures,
    )


def _fetch_source(
    fetch_with_stats: Callable[..., tuple[list[Job], SourceStats]],
    queries: list[str],
    max_pages: int,
    on_page: Callable[[list[Job]], None],
) -> tuple[list[Job], SourceStats]:
    parameters = inspect.signature(fetch_with_stats).parameters
    if "on_page" in parameters:
        return fetch_with_stats(queries, max_pages, on_page=on_page)
    return fetch_with_stats(queries, max_pages)
