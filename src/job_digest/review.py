"""Export picked and rejected jobs to CSV so the scoring can be judged (SPEC §12)."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from job_digest.config.profile import Profile
from job_digest.models.job import Job
from job_digest.storage.base import JobEvaluation, Storage

NOT_SENT_LIMIT = 30
EXCLUDED_PER_REASON = 15
COLUMNS = (
    "verdict",
    "group",
    "reason",
    "score",
    "fit",
    "title",
    "company",
    "source",
    "posted",
    "regions",
    "skills",
    "url",
)
# A spreadsheet runs a cell that starts with one of these as a formula.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")

Row = dict[str, str]


def _cell(value: str) -> str:
    return f"'{value}" if value.startswith(FORMULA_STARTS) else value


def _row(job: Job, evaluation: JobEvaluation, group: str, reason: str) -> Row:
    values = {
        "verdict": "",
        "group": group,
        "reason": reason,
        "score": str(evaluation.score),
        "fit": str(evaluation.fit),
        "title": job.title,
        "company": job.company,
        "source": job.source,
        "posted": job.posted_at.date().isoformat(),
        "regions": ", ".join(job.regions),
        "skills": ", ".join(str(s.get("name", "")) for s in evaluation.matched_skills),
        "url": job.apply_url,
    }
    return {key: _cell(value) for key, value in values.items()}


def build_rows(storage: Storage, profile: Profile, since: datetime) -> list[Row]:
    """Every sent job, the best unsent ones, and a sample of each rejection."""
    jobs = list(storage.get_jobs_for_evaluation(profile.user_id, profile.id, since))
    jobs.sort(key=lambda job: job.posted_at, reverse=True)
    evaluations = storage.get_evaluations(
        profile.user_id, profile.id, [job.id for job in jobs if job.id is not None]
    )
    sent_ids = storage.sent_job_ids(profile.user_id, profile.id)

    sent: list[Row] = []
    not_sent: list[tuple[int, Row]] = []
    excluded: dict[str, list[Row]] = {}
    for job in jobs:
        evaluation = evaluations.get(job.id) if job.id is not None else None
        if evaluation is None:
            continue
        if job.id in sent_ids:
            sent.append(_row(job, evaluation, "sent", ""))
        elif evaluation.status == "excluded":
            reason = evaluation.exclusion_reason or "unknown"
            sample = excluded.setdefault(reason, [])
            if len(sample) < EXCLUDED_PER_REASON:
                sample.append(_row(job, evaluation, "excluded", reason))
        else:
            reason = "below min_fit" if evaluation.fit < profile.min_fit else ""
            not_sent.append(
                (evaluation.score, _row(job, evaluation, "not_sent", reason))
            )

    not_sent.sort(key=lambda item: item[0], reverse=True)
    rows = sent + [row for _score, row in not_sent[:NOT_SENT_LIMIT]]
    for reason in sorted(excluded):
        rows.extend(excluded[reason])
    return rows


def write_csv(path: Path, rows: list[Row]) -> None:
    """Write the rows, keeping verdicts already typed into an earlier export."""
    verdicts: dict[str, str] = {}
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for old in csv.DictReader(handle):
                if old.get("verdict"):
                    verdicts[old.get("url") or ""] = old["verdict"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "verdict": verdicts.get(row["url"], "")})
