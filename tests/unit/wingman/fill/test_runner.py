from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

from job_digest.wingman.answers import AnswersFile
from job_digest.wingman.fill.blockers import PageState
from job_digest.wingman.fill.evidence import EvidenceStore
from job_digest.wingman.fill.runner import JobRef, run_session
from job_digest.wingman.fill.session import Browser, FormField, SessionError
from job_digest.wingman.fill.store import FillAttempt, FillStoreError
from job_digest.wingman.humanizer import Backspace, Humanizer, Key, TypeAction


class FakeBrowser:
    def __init__(
        self,
        *,
        states: list[PageState] | None = None,
        fields: Sequence[FormField] = (),
        read_overrides: dict[str, str] | None = None,
    ) -> None:
        self._states = list(states) if states is not None else []
        self._fields = list(fields)
        self._read_overrides = read_overrides or {}
        self.opened: list[str] = []
        self.typed: list[tuple[str, TypeAction]] = []
        self.selected: list[tuple[str, str]] = []
        self.values: dict[str, str] = {}
        self.current_host = "jobs.example.com"

    def open(self, url: str) -> None:
        self.opened.append(url)
        self.current_host = (urlsplit(url).hostname or "").lower()
        self.values.clear()

    def page_state(self) -> PageState:
        if self._states:
            return self._states.pop(0)
        return PageState(url_host=self.current_host, title="Application")

    def fields(self) -> Sequence[FormField]:
        return list(self._fields)

    def type_text(self, field: FormField, action: TypeAction) -> None:
        self.typed.append((field.id, action))
        current = self.values.get(field.id, "")
        if isinstance(action, Key):
            self.values[field.id] = current + action.char
        elif isinstance(action, Backspace):
            self.values[field.id] = current[:-1]

    def select_option(self, field: FormField, label: str) -> None:
        self.selected.append((field.id, label))
        self.values[field.id] = label

    def read_value(self, field: FormField) -> str:
        if field.id in self._read_overrides:
            return self._read_overrides[field.id]
        return self.values.get(field.id, "")

    def screenshot(self) -> bytes:
        return b"fake-png"

    def dom(self) -> str:
        return "<html></html>"

    def submit(self) -> None:
        raise AssertionError("filling must never call submit")


def _clock() -> datetime:
    return datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def _bank(*entries: dict[str, object]) -> AnswersFile:
    return AnswersFile.model_validate({"entries": list(entries)})


HIGH_NOTICE = {
    "id": "notice-period",
    "question": "Notice period",
    "kind": "fact",
    "answer": "30 days",
    "trust": "high",
}

MEDIUM_PORTFOLIO = {
    "id": "portfolio",
    "question": "Portfolio URL",
    "kind": "fact",
    "answer": "https://example.com/me",
    "trust": "medium",
}

NO_TRUST_CITY = {
    "id": "city",
    "question": "Current city",
    "kind": "fact",
    "answer": "Berlin",
}

HIGH_SPONSOR = {
    "id": "sponsor",
    "question": "Require visa sponsorship",
    "kind": "choice",
    "answer": "No",
    "trust": "high",
}


class FakeStore:
    def __init__(self, *, fail_on: int | None = None) -> None:
        self.attempts: list[FillAttempt] = []
        self._fail_on = fail_on

    def add(self, attempt: FillAttempt) -> None:
        if self._fail_on is not None and len(self.attempts) + 1 == self._fail_on:
            raise FillStoreError("could not record the fill attempt (OperationalError)")
        self.attempts.append(attempt)


def _job(job_id: int, host: str = "jobs.example.com") -> JobRef:
    return JobRef(
        job_id=job_id,
        url=f"https://{host}/apply/{job_id}",
        user_id="owner",
        profile_id="backend",
    )


def _run(
    tmp_path: Path,
    browser: FakeBrowser,
    jobs: list[JobRef],
    bank: AnswersFile,
    *,
    mode: str = "live",
    store: FakeStore | None = None,
    notify: object = None,
    wait: object = None,
    confirm: object = None,
    outcome: object = None,
    sleep: object = None,
    env: dict[str, str] | None = None,
) -> tuple[list[str], FakeStore, EvidenceStore]:
    evidence = EvidenceStore(tmp_path / "evidence", "20261224T120000Z", _clock)
    fake_store = store or FakeStore()
    seeds = iter(range(100, 200))
    outcomes = run_session(
        jobs,
        browser,
        bank,
        "normal@v1",
        mode,  # type: ignore[arg-type]
        fake_store,  # type: ignore[arg-type]
        evidence,
        new_seed=lambda: next(seeds),
        clock=_clock,
        env={} if env is None else env,
        sleep=sleep or (lambda _: None),  # type: ignore[arg-type]
        report_dir=tmp_path / "reports",
        unmatched_path=tmp_path / "unmatched.yaml",
        notify=notify or (lambda _: None),  # type: ignore[arg-type]
        wait_for_owner=wait or (lambda _: None),  # type: ignore[arg-type]
        ask_confirm=confirm or (lambda _: True),  # type: ignore[arg-type]
        ask_outcome=outcome or (lambda _: "applied"),  # type: ignore[arg-type]
    )
    return list(outcomes), fake_store, evidence


NOTICE_FIELD = FormField(
    id="f1", label="Notice period", field_type="text", required=True
)


def test_dry_run_types_nothing_writes_report_and_a_dry_attempt(tmp_path: Path) -> None:
    fields = [
        NOTICE_FIELD,
        FormField(
            id="f2",
            label="Require visa sponsorship",
            field_type="select",
            required=True,
            options=("Yes", "No"),
        ),
    ]
    browser = FakeBrowser(fields=fields)

    outcomes, store, evidence = _run(
        tmp_path,
        browser,
        [_job(1)],
        _bank(HIGH_NOTICE, HIGH_SPONSOR),
        mode="dry",
        outcome=lambda _: "skipped",
    )

    assert outcomes == ["skipped"]
    assert browser.typed == []
    assert browser.selected == []
    report = yaml.safe_load((tmp_path / "reports" / "1.yaml").read_text("utf-8"))
    assert report["job_id"] == "1"
    assert report["fields"][0]["planned_answer"] == "30 days"
    assert report["fields"][1]["planned_answer"] == "No"
    assert not evidence.session_dir.exists()
    (attempt,) = store.attempts
    assert attempt.live is False
    assert attempt.humanizer is None
    assert attempt.seed is None
    assert (attempt.fields_match, attempt.fields_unsure, attempt.fields_no_match) == (
        2,
        0,
        0,
    )
    assert attempt.outcome == "skipped"
    assert attempt.run_id == "20261224T120000Z"
    assert attempt.host == "jobs.example.com"


def test_live_run_types_in_humanizer_order_and_stores_humanizer_and_seed(
    tmp_path: Path,
) -> None:
    browser = FakeBrowser(fields=[NOTICE_FIELD])
    expected = Humanizer("normal@v1", seed=100).plan_typing(
        "30 days", key="Notice period"
    )

    outcomes, store, _ = _run(tmp_path, browser, [_job(2)], _bank(HIGH_NOTICE))

    assert outcomes == ["applied"]
    assert [action for _, action in browser.typed] == expected
    assert browser.values["f1"] == "30 days"
    (attempt,) = store.attempts
    assert attempt.live is True
    assert attempt.humanizer == "normal@v1"
    assert attempt.seed == 100
    assert attempt.user_id == "owner"
    assert attempt.profile_id == "backend"
    assert attempt.job_id == 2
    assert attempt.started_at <= attempt.ended_at


def test_trust_high_types_without_asking_and_others_ask(tmp_path: Path) -> None:
    fields = [
        NOTICE_FIELD,
        FormField(id="f2", label="Portfolio URL", field_type="text", required=False),
        FormField(id="f3", label="Current city", field_type="text", required=False),
    ]
    browser = FakeBrowser(fields=fields)
    asked: list[str] = []

    def confirm(prompt: str) -> bool:
        asked.append(prompt)
        return "Portfolio URL" in prompt

    _run(
        tmp_path,
        browser,
        [_job(3)],
        _bank(HIGH_NOTICE, MEDIUM_PORTFOLIO, NO_TRUST_CITY),
        confirm=confirm,
    )

    assert len(asked) == 2
    assert any("Portfolio URL" in p for p in asked)
    assert any("Current city" in p for p in asked)
    assert not any("Notice period" in p for p in asked)
    assert browser.values["f1"] == "30 days"
    assert browser.values["f2"] == "https://example.com/me"
    assert "f3" not in browser.values


def test_unsure_and_no_match_pause_and_reach_unmatched(tmp_path: Path) -> None:
    fields = [
        FormField(
            id="f1", label="Notice period details", field_type="text", required=False
        ),
        FormField(
            id="f2",
            label="Describe a time you led a team",
            field_type="textarea",
            required=False,
        ),
    ]
    waits: list[str] = []

    _, store, _ = _run(
        tmp_path,
        FakeBrowser(fields=fields),
        [_job(4)],
        _bank(HIGH_NOTICE),
        wait=waits.append,
    )

    assert len(waits) == 2
    unmatched = yaml.safe_load((tmp_path / "unmatched.yaml").read_text("utf-8"))
    questions = [item["question"] for item in unmatched["unmatched"]]
    assert questions == ["Notice period details", "Describe a time you led a team"]
    assert "30 days" not in (tmp_path / "unmatched.yaml").read_text("utf-8")
    (attempt,) = store.attempts
    assert (attempt.fields_match, attempt.fields_unsure, attempt.fields_no_match) == (
        0,
        1,
        1,
    )


def test_mismatch_at_final_screen_is_a_blocker_and_writes_evidence(
    tmp_path: Path,
) -> None:
    browser = FakeBrowser(fields=[NOTICE_FIELD], read_overrides={"f1": "60 days"})
    notices: list[str] = []
    waits: list[str] = []

    _, store, evidence = _run(
        tmp_path,
        browser,
        [_job(5)],
        _bank(HIGH_NOTICE),
        notify=notices.append,
        wait=waits.append,
        outcome=lambda _: "pause",
    )

    assert len(waits) == 1
    assert any("Notice period" in msg for msg in notices)
    assert any("mismatch" in msg.lower() for msg in notices)
    for name in ("5-screenshot.png", "5-dom.html", "5-trace.yaml"):
        assert (evidence.session_dir / name).exists()
    assert store.attempts[0].blockers == ("mismatch",)
    assert store.attempts[0].outcome == "pause"


def test_login_resumes_same_session_and_a_new_host_asks_again(tmp_path: Path) -> None:
    browser = FakeBrowser(
        states=[
            PageState(url_host="host-a.example.com", title="Sign in", needs_login=True),
            PageState(url_host="host-a.example.com", title="Application"),
            PageState(url_host="host-b.example.com", title="Sign in", needs_login=True),
            PageState(url_host="host-b.example.com", title="Application"),
        ],
        fields=[NOTICE_FIELD],
    )
    waits: list[str] = []

    _, store, _ = _run(
        tmp_path,
        browser,
        [_job(10, "host-a.example.com"), _job(11, "host-b.example.com")],
        _bank(HIGH_NOTICE),
        wait=waits.append,
    )

    assert len(waits) == 2
    assert "host-a.example.com" in waits[0]
    assert "host-b.example.com" in waits[1]
    assert [a.host for a in store.attempts] == [
        "host-a.example.com",
        "host-b.example.com",
    ]
    assert all(a.blockers == ("login",) for a in store.attempts)
    assert browser.values["f1"] == "30 days"


def test_non_login_blocker_waits_without_retrying_and_writes_evidence(
    tmp_path: Path,
) -> None:
    browser = FakeBrowser(
        states=[
            PageState(url_host="jobs.example.com", title="Challenge", has_captcha=True),
        ],
        fields=[NOTICE_FIELD],
    )
    waits: list[str] = []

    outcomes, store, evidence = _run(
        tmp_path,
        browser,
        [_job(12)],
        _bank(HIGH_NOTICE),
        wait=waits.append,
        outcome=lambda _: "skipped",
    )

    assert outcomes == ["skipped"]
    assert browser.opened == ["https://jobs.example.com/apply/12"]
    assert browser.typed == []
    assert len(waits) == 1
    assert "captcha" in waits[0].lower()
    assert (evidence.session_dir / "12-screenshot.png").exists()
    assert store.attempts[0].blockers == ("captcha",)


def test_one_session_handles_several_jobs_with_a_delay_between_them(
    tmp_path: Path,
) -> None:
    browser = FakeBrowser(fields=[NOTICE_FIELD])
    slept: list[float] = []

    outcomes, store, _ = _run(
        tmp_path,
        browser,
        [_job(20), _job(21), _job(22)],
        _bank(HIGH_NOTICE),
        sleep=slept.append,
    )

    assert outcomes == ["applied"] * 3
    assert len(browser.opened) == 3
    assert [a.job_id for a in store.attempts] == [20, 21, 22]
    assert len({a.seed for a in store.attempts}) == 3
    assert len(slept) == 2
    assert all(20 <= value <= 60 for value in slept)


def test_dry_run_does_not_sleep_between_jobs(tmp_path: Path) -> None:
    slept: list[float] = []
    _run(
        tmp_path,
        FakeBrowser(fields=[NOTICE_FIELD]),
        [_job(30), _job(31)],
        _bank(HIGH_NOTICE),
        mode="dry",
        sleep=slept.append,
    )
    assert slept == []


def test_quit_stops_the_session_after_recording_it(tmp_path: Path) -> None:
    answers = iter(["applied", "quit", "applied"])
    outcomes, store, _ = _run(
        tmp_path,
        FakeBrowser(fields=[NOTICE_FIELD]),
        [_job(40), _job(41), _job(42)],
        _bank(HIGH_NOTICE),
        outcome=lambda _: next(answers),  # type: ignore[arg-type,return-value]
    )
    assert outcomes == ["applied", "quit"]
    assert [a.outcome for a in store.attempts] == ["applied", "quit"]


def test_a_failing_store_stops_the_run_before_the_next_job(tmp_path: Path) -> None:
    browser = FakeBrowser(fields=[NOTICE_FIELD])
    notices: list[str] = []

    with pytest.raises(FillStoreError):
        _run(
            tmp_path,
            browser,
            [_job(50), _job(51)],
            _bank(HIGH_NOTICE),
            store=FakeStore(fail_on=1),
            notify=notices.append,
        )

    assert len(browser.opened) == 1
    assert any("No further job" in msg for msg in notices)


def test_the_attempt_holds_no_form_text(tmp_path: Path) -> None:
    fields = [
        FormField(id="f1", label="Notice period", field_type="text", required=True),
        FormField(
            id="f2", label="Unique Secret Question", field_type="text", required=True
        ),
    ]
    _, store, _ = _run(
        tmp_path, FakeBrowser(fields=fields), [_job(60)], _bank(HIGH_NOTICE)
    )
    text = repr(store.attempts[0])
    assert "30 days" not in text
    assert "Notice period" not in text
    assert "Unique Secret Question" not in text


def test_the_browser_seam_has_no_submit() -> None:
    assert not hasattr(Browser, "submit")


def test_runner_refuses_in_github_actions(tmp_path: Path) -> None:
    with pytest.raises(SessionError, match="GitHub Actions"):
        _run(
            tmp_path,
            FakeBrowser(),
            [_job(1)],
            _bank(HIGH_NOTICE),
            mode="dry",
            env={"GITHUB_ACTIONS": "true"},
        )


def test_logs_contain_counts_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fields = [
        FormField(
            id="f1",
            label="Unique Secret Question Label",
            field_type="text",
            required=True,
        ),
        FormField(id="f2", label="Notice period", field_type="text", required=True),
    ]
    secret_host = "secret-employer.example.com"

    with caplog.at_level(logging.INFO, logger="job_digest.wingman.fill.runner"):
        _run(
            tmp_path,
            FakeBrowser(fields=fields),
            [_job(987654, secret_host)],
            _bank(HIGH_NOTICE),
        )

    output = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "30 days" not in output
    assert "Notice period" not in output
    assert "Unique Secret Question Label" not in output
    assert secret_host not in output
    assert "987654" not in output
    assert "2" in output
