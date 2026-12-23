"""Plain-text views of stored score breakdowns and run funnels (SPEC §12).

These print job content, so the commands that use them refuse to run in
GitHub Actions.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, RunRecord

FUNNEL_KEYS = (
    "fetched",
    "new",
    "excluded",
    "scored",
    "below_min_fit",
    "selected",
    "sent",
    "store_failed",
)


def format_explain(
    job: Job, profile_id: str, evaluation: JobEvaluation | None
) -> list[str]:
    """Lines that show why one job got its status and score for one profile."""
    lines = [f"[{profile_id}]"]
    if evaluation is None:
        lines.append("  not evaluated for this profile")
        return lines
    lines.append(
        f"  status {evaluation.status}"
        + (f" ({evaluation.exclusion_reason})" if evaluation.exclusion_reason else "")
        + f", profile v{evaluation.profile_version}"
        + f", evaluated {evaluation.evaluated_at.date().isoformat()}"
    )
    lines.append(
        f"  regions {', '.join(job.regions) or '-'} ({evaluation.region_source})"
    )
    breakdown = evaluation.score_breakdown
    if not breakdown:
        lines.append("  no score breakdown (excluded before scoring)")
        return lines
    tier = breakdown.get("matched_tier")
    lines.append(
        f"  role     {breakdown.get('role_points', 0):>3}"
        + (f"  (tier {tier})" if tier is not None else "  (no tier)")
    )
    skills = breakdown.get("skills") or []
    lines.append(f"  skills   {breakdown.get('skills_fit', 0):>3}")
    for item in skills:
        lines.append(
            f"    {item.get('name')}: {item.get('location')} x{item.get('factor')}"
        )
    penalty = breakdown.get("language_penalty", 0)
    lines.append(f"  language {-int(penalty):>3}")
    lines.append(f"  = fit    {breakdown.get('fit', evaluation.fit):>3}")
    lines.append(
        f"  region   {breakdown.get('region_known', 0):>3}"
        f"  pay {breakdown.get('pay_listed', 0):>3}"
    )
    lines.append(f"  = total  {breakdown.get('total', evaluation.score):>3}")
    return lines


def format_job_header(job: Job) -> list[str]:
    return [
        f"{job.title} at {job.company} ({job.source}, id {job.id})",
        f"posted {job.posted_at.date().isoformat()}  {job.apply_url}",
    ]


def _count(value: Any) -> int:
    return int(value) if isinstance(value, int | float) else 0


def format_funnel(runs: Iterable[RunRecord]) -> list[str]:
    """One block per run: the funnel counts and the gates that excluded jobs."""
    lines: list[str] = []
    for run in runs:
        funnel = run.funnel or {}
        when = run.started_at.strftime("%Y-%m-%d %H:%M")
        fetch = "fetch" if funnel.get("did_fetch") else "no fetch"
        if funnel.get("did_fetch") and not funnel.get("fetch_complete", 1):
            fetch += " (incomplete)"
        lines.append(f"run {run.id}  {when} UTC  {run.outcome}  {fetch}")
        if not funnel:
            lines.append("  no funnel recorded")
            continue
        lines.append(
            "  " + "  ".join(f"{key} {_count(funnel.get(key))}" for key in FUNNEL_KEYS)
        )
        by_gate = funnel.get("excluded_by_gate") or {}
        if by_gate:
            ranked = sorted(
                by_gate.items(), key=lambda item: (-_count(item[1]), item[0])
            )
            lines.append(
                "  excluded by gate: "
                + ", ".join(f"{gate} {_count(count)}" for gate, count in ranked)
            )
        for source, stats in sorted((run.source_stats or {}).items()):
            lines.append(
                f"  source {source}: {_count(stats.get('jobs'))} jobs, "
                f"{_count(stats.get('requests'))} requests, "
                f"{_count(stats.get('failed_queries'))} failed queries"
            )
    return lines
