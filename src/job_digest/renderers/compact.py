"""Compact daily digest renderer."""

from __future__ import annotations

import html
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from job_digest.models.job import Job
from job_digest.renderers.message import RenderedEmail
from job_digest.storage.base import JobEvaluation

SOURCE_LABELS = {
    "himalayas": "Himalayas",
    "jobicy": "Jobicy",
    "remoteok": "Remote OK",
    "wwr": "We Work Remotely",
}


def _age_label(posted_at: datetime, now: datetime) -> str:
    posted = posted_at if posted_at.tzinfo else posted_at.replace(tzinfo=UTC)
    current = now if now.tzinfo else now.replace(tzinfo=UTC)
    days = max(0, (current.astimezone(UTC) - posted.astimezone(UTC)).days)
    return f"{days}d ago"


def _pay(job: Job) -> str:
    if job.pay_raw:
        return job.pay_raw
    if job.pay_min is None and job.pay_max is None:
        return "pay not listed"
    currency = job.currency or ""
    period = f"/{job.pay_period}" if job.pay_period else ""
    if job.pay_min is not None and job.pay_max is not None:
        amount = f"{job.pay_min}–{job.pay_max}"
    else:
        amount = str(job.pay_min or job.pay_max)
    return f"{currency} {amount}{period}".strip()


def _regions(job: Job) -> str:
    if not job.regions:
        return "–"
    return ", ".join(job.regions)


def _skills(evaluation: JobEvaluation) -> str:
    names = [
        str(item.get("name")) for item in evaluation.matched_skills if item.get("name")
    ]
    return ", ".join(names)


def _safe_http(url: str) -> bool:
    return url.startswith("http://") or url.startswith("https://")


class CompactRenderer:
    def render(
        self,
        profile_name: str,
        jobs: list[tuple[Job, JobEvaluation]],
        thin_day: bool,
        source_failures: list[str],
        timezone: str,
        now: datetime,
    ) -> RenderedEmail:
        local_now = now.astimezone(ZoneInfo(timezone))
        date_label = local_now.strftime("%-d %b")
        if jobs:
            subject = f"[{profile_name}] Job Digest — {len(jobs)} jobs · {date_label}"
        else:
            subject = f"[{profile_name}] Job Digest — no matches today"

        text_lines: list[str] = []
        html_lines: list[str] = ["<html><body>"]
        if not jobs:
            text_lines.append("No matches today.")
            html_lines.append("<p>No matches today.</p>")
        elif thin_day:
            note = "Fewer than 10 jobs qualified today."
            text_lines.append(note)
            html_lines.append(f"<p>{html.escape(note)}</p>")

        for job, evaluation in jobs:
            line1 = f"{job.title} — {job.company} · {evaluation.score}"
            line2 = " · ".join(
                [
                    job.employment_type or "–",
                    job.seniority or "–",
                    _regions(job),
                    _pay(job),
                    _age_label(job.posted_at, now),
                    f"via {SOURCE_LABELS.get(job.source, job.source)}",
                ]
            )
            line3 = _skills(evaluation)
            text_lines.extend([line1, line2, line3, ""])
            title_html = html.escape(job.title)
            company_html = html.escape(job.company)
            if _safe_http(job.apply_url):
                title_html = (
                    f'<a href="{html.escape(job.apply_url, quote=True)}">'
                    f"{title_html}</a>"
                )
            else:
                title_html = f"{title_html} ({html.escape(job.apply_url)})"
            html_lines.append(
                "<p>"
                f"{title_html} — {company_html} · {evaluation.score}<br>"
                f"{html.escape(line2)}<br>"
                f"{html.escape(line3)}"
                "</p>"
            )

        for source in source_failures:
            label = SOURCE_LABELS.get(source, source)
            footer = f"{label} was unavailable today."
            text_lines.append(footer)
            html_lines.append(f"<p>{html.escape(footer)}</p>")

        html_lines.append("</body></html>")
        return RenderedEmail(
            subject=subject,
            text="\n".join(text_lines).strip() + "\n",
            html="".join(html_lines),
        )
