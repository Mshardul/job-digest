"""Plain-text views of stored score breakdowns and run funnels.

These print job content, so the commands that use them refuse to run in
GitHub Actions.
"""

from __future__ import annotations

from collections import Counter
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


def format_queries(
    runs: Iterable[RunRecord],
    good: dict[str, set[str]],
    owners: dict[str, set[str]],
) -> list[str]:
    """One line per Himalayas query, removal candidates first.

    `good` holds each profile's good source job ids; `owners` holds the profiles
    that search each query, keyed by the casefolded query.
    """
    totals: dict[str, dict[str, int]] = {}
    found: dict[str, set[str]] = {}
    only: dict[str, set[str]] = {}
    with_data = 0
    for run in runs:
        stored = ((run.source_stats or {}).get("himalayas") or {}).get("queries")
        queries = {
            name: stats
            for name, stats in (stored or {}).items()
            if name.casefold() in owners
        }
        if not queries:
            continue
        with_data += 1
        seen = Counter(
            job_id for stats in queries.values() for job_id in set(stats["ids"])
        )
        for name, stats in queries.items():
            total = totals.setdefault(
                name, {"requests": 0, "returned": 0, "runs": 0, "failed": 0}
            )
            total["requests"] += _count(stats.get("requests"))
            total["returned"] += len(stats["ids"])
            total["runs"] += 1
            total["failed"] += int(bool(stats.get("failed")))
            found.setdefault(name, set()).update(stats["ids"])
            only.setdefault(name, set()).update(
                job_id for job_id in stats["ids"] if seen[job_id] == 1
            )
    if not totals:
        return []
    # A job reaches a profile only through that profile's own queries.
    covers = {
        name: {
            (profile, job_id)
            for profile in owners.get(name.casefold(), set())
            for job_id in found[name] & good.get(profile, set())
        }
        for name in totals
    }
    # A query that never succeeded has shown nothing about its worth.
    droppable = _droppable(covers, totals) - {
        name for name, total in totals.items() if total["failed"] == total["runs"]
    }
    jobs = {name: {job_id for _profile, job_id in covers[name]} for name in totals}
    lines = [
        f"{'requests':>8} {'returned':>8} {'only':>5} {'good':>5} {'drop':>4}  query"
    ]
    ranked = sorted(
        totals,
        key=lambda name: (
            name not in droppable,
            len(jobs[name]),
            len(only[name]),
            name,
        ),
    )
    for name in ranked:
        total = totals[name]
        line = (
            f"{total['requests']:>8} {total['returned']:>8} "
            f"{len(only[name]):>5} {len(jobs[name]):>5} "
            f"{'yes' if name in droppable else '-':>4}  {name}"
        )
        if total["runs"] < with_data:
            line += f"  ({total['runs']} runs)"
        if total["failed"]:
            line += f"  (failed {total['failed']})"
        lines.append(line)
    return lines


def _droppable(
    covers: dict[str, set[tuple[str, str]]], totals: dict[str, dict[str, int]]
) -> set[str]:
    """Queries that can all go together without losing a good job."""
    left = set().union(*covers.values())
    if not left:
        return set()
    spare = set(covers)
    while left:
        # Most uncovered jobs first, cheaper query on a tie.
        best = min(
            sorted(spare),
            key=lambda name: (-len(covers[name] & left), totals[name]["requests"]),
        )
        spare.remove(best)
        left -= covers[best]
    return spare
