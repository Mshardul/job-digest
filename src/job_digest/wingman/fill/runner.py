"""Host-independent job fill runner."""

from __future__ import annotations

import logging
import os
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml

from job_digest.wingman.answers import AnswersFile
from job_digest.wingman.fill.blockers import Blocker, detect_blocker
from job_digest.wingman.fill.evidence import EvidenceStore
from job_digest.wingman.fill.options import pick_option
from job_digest.wingman.fill.report import FieldResult, write_report
from job_digest.wingman.fill.session import Browser, FormField, SessionError
from job_digest.wingman.fill.store import (
    VALID_OUTCOMES,
    FillAttempt,
    FillStore,
    FillStoreError,
    Outcome,
)
from job_digest.wingman.humanizer import Humanizer
from job_digest.wingman.matcher import (
    MatchResult,
    match_question,
    record_unmatched,
    top_candidates,
)
from job_digest.wingman.matcher import Outcome as MatchOutcome

logger = logging.getLogger(__name__)

Mode = Literal["dry", "live"]
DEFAULT_REPORT_DIR = Path("private") / "fill-reports"
DEFAULT_UNMATCHED_PATH = Path("private") / "unmatched.yaml"


def _default_wait(prompt: str) -> None:
    input(prompt)


def _default_confirm(prompt: str) -> bool:
    return input(prompt).strip().lower() in ("y", "yes")


def _default_outcome(prompt: str) -> Outcome:
    while True:
        raw = input(prompt).strip().lower()
        if raw in VALID_OUTCOMES:
            return raw  # type: ignore[return-value]


def _write_evidence(
    evidence: EvidenceStore,
    browser: Browser,
    traces: list[dict[str, object]],
    job_id: int,
) -> None:
    # One run covers several jobs, so each job's files carry its id.
    try:
        evidence.write(f"{job_id}-screenshot.png", browser.screenshot())
    except Exception:
        pass
    try:
        evidence.write(f"{job_id}-dom.html", browser.dom())
    except Exception:
        pass
    try:
        evidence.write(
            f"{job_id}-trace.yaml", yaml.safe_dump({"traces": traces}, sort_keys=False)
        )
    except Exception:
        pass


def _is_option_field(field: FormField) -> bool:
    if field.field_type in ("select", "radio"):
        return True
    return field.field_type == "checkbox" and bool(field.options)


def _resolve_trust(answers: AnswersFile, entry_id: str | None) -> str | None:
    if entry_id is None:
        return None
    for entry in answers.entries:
        if entry.id == entry_id:
            return entry.trust
    return None


@dataclass(frozen=True)
class JobRef:
    """A stored job to fill; the keys the attempt row needs travel with it."""

    job_id: int
    url: str
    user_id: str
    profile_id: str


@dataclass(frozen=True)
class JobResult:
    outcome: Outcome
    host: str
    fields_match: int = 0
    fields_unsure: int = 0
    fields_no_match: int = 0
    blockers: tuple[str, ...] = ()


def _default_seed() -> int:
    return secrets.randbits(31)


def _counts(fields: Sequence[FieldResult]) -> tuple[int, int, int]:
    return (
        sum(1 for f in fields if f.outcome == "match"),
        sum(1 for f in fields if f.outcome == "unsure"),
        sum(1 for f in fields if f.outcome == "no_match"),
    )


def _alert_blocker(blocker: Blocker, host: str) -> str:
    if blocker.kind == "login":
        return f"Login required on {host}. Log in in the browser, then press ENTER."
    detail = f": {blocker.detail}" if blocker.detail else ""
    return f"Blocker ({blocker.kind}){detail}. Resolve manually, then press ENTER."


def run_job(
    job: JobRef,
    browser: Browser,
    answers: AnswersFile,
    humanizer: Humanizer,
    mode: Mode,
    evidence: EvidenceStore,
    *,
    report_dir: Path = DEFAULT_REPORT_DIR,
    unmatched_path: Path = DEFAULT_UNMATCHED_PATH,
    notify: Callable[[str], None] = print,
    wait_for_owner: Callable[[str], None] = _default_wait,
    ask_confirm: Callable[[str], bool] = _default_confirm,
    ask_outcome: Callable[[str], Outcome] = _default_outcome,
) -> JobResult:
    """Fill or dry-run one application form, stopping before submit."""
    traces: list[dict[str, object]] = []
    report_fields: list[FieldResult] = []
    unmatched_results: list[MatchResult] = []
    filled: list[tuple[FormField, str]] = []
    blockers: list[str] = []
    host = ""
    report_id = str(job.job_id)

    try:
        browser.open(job.url)
        state = browser.page_state()
        host = state.url_host
        blocker = detect_blocker(state)
        while blocker is not None and blocker.kind == "login":
            blockers.append(blocker.kind)
            message = _alert_blocker(blocker, state.url_host)
            notify(message)
            wait_for_owner(message)
            state = browser.page_state()
            host = state.url_host
            blocker = detect_blocker(state)

        if blocker is not None:
            blockers.append(blocker.kind)
            message = _alert_blocker(blocker, state.url_host)
            _write_evidence(evidence, browser, traces, job.job_id)
            notify(message)
            wait_for_owner(message)
            outcome = ask_outcome("Outcome (applied/skipped/pause/quit): ")
            logger.info("fill %s: stopped on blocker", mode)
            return JobResult(outcome, host, blockers=tuple(blockers))

        fields = browser.fields()
        for field in fields:
            match = match_question(field.label, answers, profile=job.profile_id)
            trace = top_candidates(field.label, answers, n=3)
            traces.append(
                {
                    "label": field.label,
                    "candidates": [
                        {
                            "entry_id": c.entry_id,
                            "wording": c.wording,
                            "score": c.score,
                        }
                        for c in trace.candidates
                    ],
                    "gap": trace.gap,
                }
            )
            option_field = _is_option_field(field)
            field_outcome: MatchOutcome
            planned: str | None
            if option_field:
                if match.outcome == "match" and match.answer is not None:
                    pick = pick_option(match.answer, field.options)
                    if pick.outcome == "match" and pick.label is not None:
                        planned = pick.label
                        field_outcome = "match"
                    else:
                        planned = None
                        field_outcome = "unsure"
                else:
                    planned = None
                    field_outcome = match.outcome
            else:
                planned = match.answer if match.outcome == "match" else None
                field_outcome = match.outcome

            report_fields.append(
                FieldResult(
                    label=field.label,
                    required=field.required,
                    outcome=field_outcome,
                    entry_id=match.entry_id,
                    score=match.score,
                    planned_answer=planned,
                )
            )

            if field_outcome != "match":
                unmatched_results.append(
                    MatchResult(
                        question=field.label,
                        outcome=field_outcome,
                        score=match.score,
                        entry_id=match.entry_id,
                        matched_wording=match.matched_wording,
                        answer=None,
                    )
                )
                if mode == "live":
                    wait_for_owner(
                        f"Answer '{field.label}' in the browser, then press ENTER."
                    )
                continue

            if mode == "live" and planned is not None:
                trust = _resolve_trust(answers, match.entry_id)
                if trust != "high":
                    approved = ask_confirm(
                        f"Fill '{field.label}' with prepared answer? [y/N]: "
                    )
                    if not approved:
                        continue
                if option_field:
                    browser.select_option(field, planned)
                else:
                    for action in humanizer.plan_typing(planned, key=field.label):
                        browser.type_text(field, action)
                filled.append((field, planned))

        if unmatched_results:
            record_unmatched(unmatched_path, unmatched_results)

        if mode == "dry":
            write_report(report_dir, report_id, report_fields)
        else:
            mismatched = [
                field.label
                for field, expected in filled
                if browser.read_value(field) != expected
            ]
            if mismatched:
                mismatch = Blocker(
                    kind="mismatch",
                    detail=", ".join(mismatched),
                    labels=tuple(mismatched),
                )
                blockers.append(mismatch.kind)
                _write_evidence(evidence, browser, traces, job.job_id)
                message = _alert_blocker(mismatch, state.url_host)
                notify(message)
                wait_for_owner(message)
    except Exception as exc:
        _write_evidence(evidence, browser, traces, job.job_id)
        logger.error("fill %s: failed (%s)", mode, type(exc).__name__)
        raise

    outcome = ask_outcome("Outcome (applied/skipped/pause/quit): ")
    n_match, n_unsure, n_no_match = _counts(report_fields)
    logger.info(
        "fill %s: %d fields, %d filled, %d unmatched",
        mode,
        len(report_fields),
        len(filled),
        len(unmatched_results),
    )
    return JobResult(
        outcome,
        host,
        fields_match=n_match,
        fields_unsure=n_unsure,
        fields_no_match=n_no_match,
        blockers=tuple(blockers),
    )


def run_session(
    jobs: Sequence[JobRef],
    browser: Browser,
    answers: AnswersFile,
    humanizer_profile: str,
    mode: Mode,
    store: FillStore,
    evidence: EvidenceStore,
    *,
    new_seed: Callable[[], int] = _default_seed,
    clock: Callable[[], datetime] | None = None,
    env: Mapping[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    report_dir: Path = DEFAULT_REPORT_DIR,
    unmatched_path: Path = DEFAULT_UNMATCHED_PATH,
    notify: Callable[[str], None] = print,
    wait_for_owner: Callable[[str], None] = _default_wait,
    ask_confirm: Callable[[str], bool] = _default_confirm,
    ask_outcome: Callable[[str], Outcome] = _default_outcome,
) -> list[Outcome]:
    """Fill the jobs in order in one browser session; stop on ``quit``."""
    active_env = os.environ if env is None else env
    if active_env.get("GITHUB_ACTIONS") == "true":
        raise SessionError("form filling never runs in GitHub Actions")

    now = clock or (lambda: datetime.now(UTC))
    live = mode == "live"
    outcomes: list[Outcome] = []
    for index, job in enumerate(jobs):
        # Each job gets its own seed so it replays alone.
        humanizer = Humanizer(humanizer_profile, seed=new_seed())
        if live and index > 0:
            sleep(humanizer.job_delay_ms(str(job.job_id)) / 1000)
        started_at = now()
        result = run_job(
            job,
            browser,
            answers,
            humanizer,
            mode,
            evidence,
            report_dir=report_dir,
            unmatched_path=unmatched_path,
            notify=notify,
            wait_for_owner=wait_for_owner,
            ask_confirm=ask_confirm,
            ask_outcome=ask_outcome,
        )
        attempt = FillAttempt(
            user_id=job.user_id,
            profile_id=job.profile_id,
            job_id=job.job_id,
            run_id=evidence.session_id,
            host=result.host,
            live=live,
            outcome=result.outcome,
            started_at=started_at,
            ended_at=now(),
            humanizer=humanizer.profile_id if live else None,
            seed=humanizer.seed if live else None,
            fields_match=result.fields_match,
            fields_unsure=result.fields_unsure,
            fields_no_match=result.fields_no_match,
            blockers=result.blockers,
        )
        try:
            store.add(attempt)
        except FillStoreError as exc:
            notify(f"{exc}. No further job will start.")
            raise
        outcomes.append(result.outcome)
        if result.outcome == "quit":
            break
    return outcomes
